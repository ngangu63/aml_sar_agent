"""
api/main.py
────────────
FastAPI service exposing the AML SAR Agent.

Endpoints:
  GET  /                          health check
  GET  /scenarios                 list all test scenarios
  POST /analyze                   run agent on a Walmart alert
  POST /analyze/scenario/{name}   run agent on a pre-built test scenario
  GET  /approvals                 list pending HITL approvals
  GET  /approvals/{id}            get approval details + SAR
  POST /approvals/{id}/decide     human posts approve/reject decision
  GET  /sar/{sar_id}              retrieve filed SAR JSON
  GET  /sessions/{session_id}     get full agent session state
  POST /approvals/{id}/decide     human posts approve/reject decision
  GET  /docs                      Swagger UI (auto-generated)
"""
from __future__ import annotations

import asyncio
import os
import json
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, BackgroundTasks, Path, Body
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from config import (
    AgentState,
    ApprovalDecision,
    ApprovalResponse,
    WalmartAlert,
    ScenarioType,
    settings,
)
from agents.aml_agent import run_aml_agent
from middleware.hitl import (
    get_pending_approvals,
    get_approval_request,
    post_approval_decision,
)
from data.sample_cases import ALL_SCENARIOS

# ─────────────────────────────────────────────────────────────────────────────
# In-memory session store (replace with Redis/DB in production)
# ─────────────────────────────────────────────────────────────────────────────
_sessions: dict[str, AgentState] = {}
_background_tasks: dict[str, asyncio.Task] = {}

# ─────────────────────────────────────────────────────────────────────────────
# App factory
# ─────────────────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(settings.sar_storage_path, exist_ok=True)
    yield

app = FastAPI(
    title="Walmart AML SAR Filing Agent",
    description=(
        "AI-powered Anti-Money Laundering agent that analyses Walmart retail "
        "transaction alerts, investigates them using 7 MCP servers, generates "
        "FinCEN SAR filings, requires human approval before submission, and "
        "maintains a full audit trail."
    ),
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ─────────────────────────────────────────────────────────────────────────────
# Request / Response Models
# ─────────────────────────────────────────────────────────────────────────────

class AnalyzeRequest(BaseModel):
    alert: WalmartAlert

    model_config = {"json_schema_extra": {
        "example": {
            "alert": {
                "alertId": "ALT-TEST-001",
                "customerId": "CUST-TEST-001",
                "scenarioId": "SCN-STRUCT-01",
                "scenarioType": "STRUCTURING",
                "alertScore": 91.0,
                "status": "OPEN",
                "createdDate": "2026-06-04T10:00:00",
                "transactions": [
                    {
                        "transactionId": "TXN-AABBCC01",
                        "customerId": "CUST-TEST-001",
                        "storeId": "WMT-101",
                        "transactionType": "PURCHASE",
                        "amount": 9500.00,
                        "paymentMethod": "CASH",
                        "timestamp": "2026-06-03T14:22:00",
                    }
                ],
            }
        }
    }}

class DecisionRequest(BaseModel):
    decision: ApprovalDecision
    approver_id: str
    comments: Optional[str] = ""

    model_config = {"json_schema_extra": {
        "example": {
            "decision": "APPROVED",
            "approver_id": "compliance.officer@walmart.com",
            "comments": "Reviewed all evidence. SAR warranted.",
        }
    }}

class SessionResponse(BaseModel):
    session_id: str
    status: str
    message: str
    alert_id: Optional[str] = None

# ─────────────────────────────────────────────────────────────────────────────
# Background runner (so analyze returns immediately)
# ─────────────────────────────────────────────────────────────────────────────

async def _run_agent_background(alert: WalmartAlert, session_id_hint: str) -> None:
    """Run the agent and store result in session store."""
    try:
        result = await run_aml_agent(alert)
        _sessions[result.session_id] = result
        # Also index by hint if different
        if session_id_hint != result.session_id:
            _sessions[session_id_hint] = result
    except Exception as exc:
        # Store error state
        err_state = AgentState(
            session_id=session_id_hint,
            alert=alert,
            errors=[str(exc)],
        )
        _sessions[session_id_hint] = err_state

# ─────────────────────────────────────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": "Walmart AML SAR Filing Agent",
        "version": "1.0.0",
        "model": settings.openai_model,
        "hitl_auto_approve": settings.hitl_auto_approve,
        "timestamp": datetime.utcnow().isoformat(),
    }


@app.get("/scenarios", tags=["Test Data"])
async def list_scenarios():
    """List all available pre-built test scenarios."""
    return {
        "scenarios": [
            {
                "key": key,
                "description": val["description"],
                "scenario_type": val["alert"].scenarioType.value,
                "alert_score": val["alert"].alertScore,
                "customer_id": val["alert"].customerId,
                "transaction_count": len(val["alert"].transactions),
            }
            for key, val in ALL_SCENARIOS.items()
        ]
    }


@app.get("/scenarios/{scenario_name}", tags=["Test Data"])
async def get_scenario_detail(scenario_name: str):
    """Get full detail of a specific test scenario."""
    if scenario_name not in ALL_SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Scenario '{scenario_name}' not found")
    sc = ALL_SCENARIOS[scenario_name]
    return {
        "key": scenario_name,
        "description": sc["description"],
        "alert": sc["alert"].model_dump(),
        "customer": sc["customer"].model_dump(),
        "person": sc["person"].model_dump(),
    }


@app.post("/analyze", tags=["Agent"], response_model=SessionResponse)
async def analyze_alert(request: AnalyzeRequest, background_tasks: BackgroundTasks):
    """
    Submit a Walmart AML alert for agent analysis.
    
    The agent will:
    1. Gather intelligence via 7 MCP servers
    2. Assess risk and decide SAR/no-SAR
    3. Build the FinCEN SAR
    4. Pause for HITL approval (see /approvals)
    5. Submit to FinCEN if approved
    
    Returns a session_id to track progress via GET /sessions/{session_id}.
    """
    from config import AgentState
    import uuid as _uuid
    session_id = str(_uuid.uuid4())
    background_tasks.add_task(_run_agent_background, request.alert, session_id)
    return SessionResponse(
        session_id=session_id,
        status="STARTED",
        message="Agent started. Poll /sessions/{session_id} for status. Check /approvals for HITL gate.",
        alert_id=request.alert.alertId,
    )


@app.post("/analyze/scenario/{scenario_name}", tags=["Agent"], response_model=SessionResponse)
async def analyze_scenario(scenario_name: str, background_tasks: BackgroundTasks):
    """
    Run the AML agent on a pre-built test scenario.
    
    Available scenarios: structuring, threshold_avoidance, store_hopping, 
    smurfing, high_return_activity, gift_card_abuse, repeated_merchandise, high_cash_activity
    """
    if scenario_name not in ALL_SCENARIOS:
        raise HTTPException(
            status_code=404,
            detail=f"Scenario '{scenario_name}' not found. Available: {list(ALL_SCENARIOS.keys())}"
        )
    sc = ALL_SCENARIOS[scenario_name]
    alert = sc["alert"]

    import uuid as _uuid
    session_id = str(_uuid.uuid4())
    background_tasks.add_task(_run_agent_background, alert, session_id)

    return SessionResponse(
        session_id=session_id,
        status="STARTED",
        message=f"Agent started for scenario '{scenario_name}'. Poll /sessions/{session_id}. Check /approvals for HITL.",
        alert_id=alert.alertId,
    )


@app.get("/sessions/{session_id}", tags=["Agent"])
async def get_session(session_id: str):
    """Get the current state of an agent session."""
    state = _sessions.get(session_id)
    if not state:
        # Check if it's still running in background
        return JSONResponse(
            status_code=202,
            content={
                "session_id": session_id,
                "status": "PROCESSING",
                "message": "Agent is still running. Check /approvals if awaiting HITL.",
            }
        )

    sar_status = None
    if state.draft_sar:
        sar_status = state.draft_sar.status.value

    return {
        "session_id": state.session_id,
        "status": "COMPLETE",
        "alert_id": state.alert.alertId if state.alert else None,
        "customer_id": state.alert.customerId if state.alert else None,
        "risk_score": state.risk_assessment.get("composite_risk_score"),
        "risk_level": state.risk_assessment.get("risk_level"),
        "final_decision": state.risk_assessment.get("final_decision"),
        "sar_id": state.draft_sar.sarId if state.draft_sar else None,
        "sar_status": sar_status,
        "approval_decision": state.approval_decision.value,
        "approver_id": state.approver_id,
        "submission_result": state.submission_result,
        "sanctions_hit": state.sanctions_hit,
        "watchlist_hit": state.watchlist_hit,
        "errors": state.errors,
        "tool_executions": state.tool_executions,
        "created_at": state.created_at,
    }


@app.get("/approvals", tags=["HITL"])
async def list_pending_approvals():
    """
    List all SAR filings awaiting human approval.
    
    Use POST /approvals/{approval_id}/decide to approve or reject.
    """
    pending = get_pending_approvals()
    return {
        "pending_count": len(pending),
        "approvals": pending,
        "instructions": "POST to /approvals/{approval_id}/decide with {decision, approver_id, comments}",
    }


@app.get("/approvals/{approval_id}", tags=["HITL"])
async def get_approval_detail(approval_id: str):
    """Get full details of a pending approval including the complete SAR."""
    req = get_approval_request(approval_id)
    if not req:
        raise HTTPException(status_code=404, detail=f"Approval '{approval_id}' not found")
    return {
        "approval_id": req.approval_id,
        "session_id": req.session_id,
        "requested_at": req.requested_at,
        "timeout_seconds": req.timeout_seconds,
        "agent_recommendation": req.agent_recommendation,
        "risk_summary": req.risk_summary,
        "draft_sar": json.loads(req.sar.model_dump_json()),
    }


@app.post("/approvals/{approval_id}/decide", tags=["HITL"])
async def post_decision(
    approval_id: str,
    request: DecisionRequest,
):
    """
    Submit a human approval decision for a pending SAR.
    
    - **decision**: APPROVED or REJECTED  
    - **approver_id**: Your compliance officer ID / email  
    - **comments**: Optional review comments
    """
    req = get_approval_request(approval_id)
    if not req:
        raise HTTPException(status_code=404, detail=f"Approval '{approval_id}' not found or already decided")

    response = ApprovalResponse(
        approval_id=approval_id,
        session_id=req.session_id,
        decision=request.decision,
        approver_id=request.approver_id,
        comments=request.comments or "",
    )
    success = post_approval_decision(approval_id, response)
    if not success:
        raise HTTPException(status_code=409, detail="Decision could not be recorded (already decided?)")

    return {
        "approval_id": approval_id,
        "decision": request.decision.value,
        "approver_id": request.approver_id,
        "decided_at": response.decided_at,
        "message": (
            "SAR approved and queued for FinCEN submission."
            if request.decision == ApprovalDecision.APPROVED
            else "SAR rejected. Case will be closed."
        ),
    }


@app.get("/sar/{sar_id}", tags=["SAR"])
async def get_sar(sar_id: str):
    """Retrieve a filed SAR by ID (reads from disk storage)."""
    sar_path = f"{settings.sar_storage_path}/{sar_id}.json"
    if not os.path.exists(sar_path):
        raise HTTPException(status_code=404, detail=f"SAR '{sar_id}' not found")
    with open(sar_path) as f:
        return json.load(f)


@app.get("/sar", tags=["SAR"])
async def list_sars():
    """List all SAR files stored on disk."""
    sar_files = []
    if os.path.exists(settings.sar_storage_path):
        for fname in os.listdir(settings.sar_storage_path):
            if fname.endswith(".json"):
                fpath = f"{settings.sar_storage_path}/{fname}"
                try:
                    with open(fpath) as f:
                        data = json.load(f)
                    sar_files.append({
                        "sar_id": data.get("sarId"),
                        "status": data.get("status"),
                        "bsa_tracking_id": data.get("bsaTrackingId"),
                        "filing_date": data.get("filing", {}).get("filingDate"),
                        "subjects": [
                            f"{s.get('firstName','')} {s.get('lastName','')}".strip()
                            for s in data.get("subjects", [])
                        ],
                        "file": fname,
                    })
                except Exception:
                    pass
    return {"total": len(sar_files), "sars": sar_files}


@app.delete("/sessions", tags=["Admin"])
async def clear_sessions():
    """Clear all in-memory sessions (admin/testing use)."""
    _sessions.clear()
    return {"message": "All sessions cleared"}
