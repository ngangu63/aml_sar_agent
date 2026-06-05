"""
agents/aml_agent.py
────────────────────
LangGraph-based AML SAR Filing Agent.

Graph nodes:
  1. ingest_alert          – parse incoming Walmart AML alert
  2. gather_intelligence   – run all 7 MCP tools in parallel
  3. assess_risk           – LLM reasoning over MCP outputs
  4. decide_sar            – LLM decides FILE_SAR or NO_SAR
  5. build_sar             – LLM fills FinCEN SAR JSON from Walmart data
  6. hitl_gate             – Human-in-the-Loop approval pause
  7. submit_sar            – submit approved SAR to FinCEN
  8. close_case            – update case management, audit trail
  9. end                   – terminal node
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, date, timedelta
from typing import Any, Literal

from langchain_openai import ChatOpenAI
from langchain_core.messages import SystemMessage, HumanMessage
from langgraph.graph import StateGraph, END

from config import (
    AgentState,
    ApprovalDecision,
    FinCENSAR,
    SARFiling,
    SARFinancialInstitution,
    SARSubject,
    SARTransaction,
    SARAlert,
    SARCase,
    SuspiciousActivity,
    SARNarrative,
    SARAudit,
    SARAddress,
    SARStatus,
    ActivityCategory,
    FilingType,
    RiskRating,
    WalmartAlert,
    settings,
)
from mcp_servers.tools import get_mcp_tools
from middleware.hitl import create_approval_request, wait_for_approval

# ─────────────────────────────────────────────────────────────────────────────
# LLM
# ─────────────────────────────────────────────────────────────────────────────

def _get_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.openai_model,
        temperature=0,
        openai_api_key=settings.openai_api_key,
    )

# ─────────────────────────────────────────────────────────────────────────────
# Node 1 – Ingest Alert
# ─────────────────────────────────────────────────────────────────────────────

def node_ingest_alert(state: dict) -> dict:
    """Validate and parse the incoming Walmart AML alert."""
    agent_state = AgentState(**state)
    alert = agent_state.alert

    if not alert:
        agent_state.errors.append("No alert provided to agent.")
        return agent_state.model_dump()

    agent_state.tool_executions.append({
        "node": "ingest_alert",
        "alert_id": alert.alertId,
        "scenario_type": alert.scenarioType,
        "customer_id": alert.customerId,
        "alert_score": alert.alertScore,
        "timestamp": datetime.utcnow().isoformat(),
    })

    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 2 – Gather Intelligence (all 7 MCP tools)
# ─────────────────────────────────────────────────────────────────────────────

def node_gather_intelligence(state: dict) -> dict:
    """Invoke all MCP tools to enrich the alert with intelligence."""
    agent_state = AgentState(**state)
    alert = agent_state.alert
    if not alert:
        return agent_state.model_dump()

    tools = {t.name: t for t in get_mcp_tools()}
    cid = alert.customerId

    executions = []

    # MCP-1: Transaction Intelligence
    txn_result = json.loads(tools["mcp_transaction_intelligence"].invoke({
        "customer_id": cid,
        "days_back": 90,
        "min_amount": 0.0,
    }))
    executions.append({"tool": "mcp_transaction_intelligence", "result_keys": list(txn_result.keys())})

    # MCP-2: Customer 360
    cust_result = json.loads(tools["mcp_customer360"].invoke({
        "customer_id": cid,
        "include_linked_parties": True,
    }))
    executions.append({"tool": "mcp_customer360", "result_keys": list(cust_result.keys())})

    # MCP-3: Risk Scoring
    risk_result = json.loads(tools["mcp_risk_scoring"].invoke({
        "customer_id": cid,
        "transaction_ids": [],
        "scenario_type": alert.scenarioType.value,
    }))
    executions.append({"tool": "mcp_risk_scoring", "result_keys": list(risk_result.keys())})

    # MCP-4: Case Management — create case
    case_result = json.loads(tools["mcp_case_management"].invoke({
        "action": "create_case",
        "customer_id": cid,
        "priority": "HIGH",
    }))
    executions.append({"tool": "mcp_case_management", "action": "create_case"})

    # MCP-5: Sanctions Screening
    sanctions_result = json.loads(tools["mcp_sanctions_screening"].invoke({
        "first_name": cust_result.get("firstName", ""),
        "last_name": cust_result.get("lastName", ""),
        "dob": cust_result.get("dob", ""),
        "country": "US",
    }))
    executions.append({"tool": "mcp_sanctions_screening", "hit": sanctions_result.get("hit")})

    # MCP-6: Watchlist
    watchlist_result = json.loads(tools["mcp_watchlist"].invoke({
        "customer_id": cid,
        "first_name": cust_result.get("firstName", ""),
        "last_name": cust_result.get("lastName", ""),
    }))
    executions.append({"tool": "mcp_watchlist", "on_list": watchlist_result.get("internal_watchlist")})

    # MCP-7: Network Analysis
    network_result = json.loads(tools["mcp_network_analysis"].invoke({
        "customer_id": cid,
        "max_hops": 2,
    }))
    executions.append({"tool": "mcp_network_analysis", "ring_detected": network_result.get("ring_detected")})

    # Persist results
    agent_state.network_analysis = network_result
    agent_state.sanctions_hit = sanctions_result.get("hit", False)
    agent_state.watchlist_hit = watchlist_result.get("internal_watchlist", False)

    agent_state.risk_assessment = {
        "customer_id": cid,
        "customer_name": f"{cust_result.get('firstName','')} {cust_result.get('lastName','')}",
        "dob": cust_result.get("dob"),
        "occupation": cust_result.get("occupation"),
        "phone": cust_result.get("phone"),
        "email": cust_result.get("email"),
        "risk_rating": cust_result.get("riskRating"),
        "composite_risk_score": risk_result["scores"]["composite_risk_score"],
        "structuring_score": risk_result["scores"]["structuring_score"],
        "threshold_avoidance_score": risk_result["scores"]["threshold_avoidance_score"],
        "network_risk_score": risk_result["scores"]["network_risk_score"],
        "reason_codes": risk_result.get("reason_codes", []),
        "recommendation": risk_result.get("recommendation"),
        "total_cash_amount": txn_result.get("total_cash_amount"),
        "transaction_count": txn_result.get("transaction_count"),
        "stores_visited": txn_result.get("aml_flags", {}).get("stores_visited", []),
        "structuring_flags": txn_result.get("aml_flags", {}),
        "sanctions_hit": sanctions_result.get("hit"),
        "sanctions_matches": sanctions_result.get("matches", []),
        "watchlist_hit": watchlist_result.get("internal_watchlist"),
        "pep_match": watchlist_result.get("pep_match"),
        "prior_sars": watchlist_result.get("prior_sars", 0),
        "prior_ctrs": watchlist_result.get("prior_ctrs", 0),
        "ring_detected": network_result.get("ring_detected"),
        "linked_customers": network_result.get("linked_customers", []),
        "case_id": case_result.get("caseId"),
        "raw_transactions": txn_result.get("transactions", []),
        "scenario_type": alert.scenarioType.value,
        "alert_score": alert.alertScore,
        "total_spend_12m": cust_result.get("totalSpend12Months"),
        "gift_card_volume": cust_result.get("giftCardPurchases12Months"),
        "total_returns_12m": cust_result.get("totalReturns12Months"),
        "linked_parties": cust_result.get("linkedParties", []),
    }

    agent_state.tool_executions.extend(executions)
    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 3 – Assess Risk (LLM)
# ─────────────────────────────────────────────────────────────────────────────

def node_assess_risk(state: dict) -> dict:
    """LLM synthesizes all MCP intelligence into a risk assessment."""
    agent_state = AgentState(**state)
    ra = agent_state.risk_assessment
    alert = agent_state.alert

    llm = _get_llm()
    system = SystemMessage(content="""You are a senior AML (Anti-Money Laundering) analyst 
at Walmart Financial Crimes Intelligence. Your task is to synthesize intelligence gathered 
from multiple MCP servers and produce a structured risk assessment for a suspicious activity alert.
Be precise, evidence-based, and cite specific data points. 
Respond ONLY with a valid JSON object containing keys:
- risk_level (CRITICAL/HIGH/MEDIUM/LOW)
- sar_warranted (true/false)
- primary_typology (string - main AML typology)
- key_red_flags (list of strings)
- narrative_summary (3-5 sentences for SAR narrative)
- analyst_assessment (2-3 sentences)
- recommended_action (FILE_SAR/MONITOR/CLOSE)
""")

    user = HumanMessage(content=f"""
Alert Details:
- Alert ID: {alert.alertId if alert else 'N/A'}
- Scenario: {alert.scenarioType.value if alert else 'N/A'}
- Alert Score: {alert.alertScore if alert else 'N/A'}

Intelligence Summary:
{json.dumps(ra, indent=2, default=str)}
""")

    response = llm.invoke([system, user])
    content = response.content.strip()

    # Clean JSON fences if present
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]

    try:
        llm_assessment = json.loads(content)
    except Exception:
        llm_assessment = {
            "risk_level": "HIGH",
            "sar_warranted": True,
            "primary_typology": ra.get("scenario_type", "STRUCTURING"),
            "key_red_flags": ra.get("reason_codes", []),
            "narrative_summary": "Suspicious cash activity detected requiring SAR filing.",
            "analyst_assessment": "Risk indicators consistent with AML typology.",
            "recommended_action": "FILE_SAR",
        }

    agent_state.risk_assessment.update(llm_assessment)
    agent_state.tool_executions.append({
        "node": "assess_risk",
        "llm_model": settings.openai_model,
        "risk_level": llm_assessment.get("risk_level"),
        "sar_warranted": llm_assessment.get("sar_warranted"),
    })

    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 4 – Decide SAR
# ─────────────────────────────────────────────────────────────────────────────

def node_decide_sar(state: dict) -> dict:
    """Route: FILE_SAR or NO_SAR based on risk assessment."""
    agent_state = AgentState(**state)
    ra = agent_state.risk_assessment

    # Strong-signal auto-escalation rules
    auto_file = (
        ra.get("sanctions_hit")
        or ra.get("composite_risk_score", 0) >= 85
        or ra.get("sar_warranted", False)
    )

    agent_state.risk_assessment["final_decision"] = "FILE_SAR" if auto_file else "NO_SAR"
    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 5 – Build SAR (LLM fills FinCEN SAR JSON)
# ─────────────────────────────────────────────────────────────────────────────

def node_build_sar(state: dict) -> dict:
    """LLM constructs a complete FinCEN SAR from Walmart intelligence."""
    agent_state = AgentState(**state)
    ra = agent_state.risk_assessment
    alert = agent_state.alert

    llm = _get_llm()
    system = SystemMessage(content="""You are a FinCEN SAR specialist at Walmart. 
Your task is to generate the narrative and key SAR fields from investigation data.
Return ONLY a JSON object with these keys:
- narrative_summary (full SAR narrative, 200-500 words)
- analyst_assessment (2-3 sentences)
- recommended_action (string)
- activity_categories (list from: STRUCTURING, THRESHOLD_AVOIDANCE, MONEY_LAUNDERING, 
  FRAUD, UNUSUAL_CASH_ACTIVITY, SUSPICIOUS_WIRE_ACTIVITY)
- structuring_indicators (object with boolean keys: belowCtrThreshold, multipleBranches, 
  multipleAccounts, rapidCashDeposits)
""")

    user = HumanMessage(content=f"""
Generate SAR content for this investigation:

Customer: {ra.get('customer_name')} | Occupation: {ra.get('occupation')}
Risk Score: {ra.get('composite_risk_score')} | Risk Rating: {ra.get('risk_rating')}
Scenario: {ra.get('scenario_type')}
Total Cash: ${ra.get('total_cash_amount', 0):,.2f} over 90 days
Transactions: {ra.get('transaction_count')} across {len(ra.get('stores_visited', []))} stores
Prior SARs: {ra.get('prior_sars')} | Prior CTRs: {ra.get('prior_ctrs')}
Sanctions Hit: {ra.get('sanctions_hit')} | Watchlist: {ra.get('watchlist_hit')}
Ring Detected: {ra.get('ring_detected')}
Red Flags: {', '.join(ra.get('key_red_flags', []))}
Primary Typology: {ra.get('primary_typology')}
""")

    response = llm.invoke([system, user])
    content = response.content.strip()
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"):
            content = content[4:]

    try:
        sar_fields = json.loads(content)
    except Exception:
        sar_fields = {
            "narrative_summary": ra.get("narrative_summary", "Suspicious activity detected."),
            "analyst_assessment": ra.get("analyst_assessment", ""),
            "recommended_action": "File SAR with FinCEN within 30 days.",
            "activity_categories": [ra.get("scenario_type", "STRUCTURING")],
            "structuring_indicators": {
                "belowCtrThreshold": True,
                "multipleBranches": len(ra.get("stores_visited", [])) > 3,
                "multipleAccounts": False,
                "rapidCashDeposits": True,
            },
        }

    # ── Map Walmart data → FinCEN SAR structure ───────────────────────────
    cid = alert.customerId if alert else "UNKNOWN"
    today = date.today().isoformat()
    ninety_ago = (date.today() - timedelta(days=90)).isoformat()

    subject = SARSubject(
        subjectId=f"SUBJ-{cid}",
        subjectType="PERSON",
        firstName=ra.get("customer_name", "").split()[0] if ra.get("customer_name") else None,
        lastName=" ".join(ra.get("customer_name", "").split()[1:]) if ra.get("customer_name") else None,
        dateOfBirth=ra.get("dob"),
        occupation=ra.get("occupation"),
        riskRating=RiskRating(ra.get("risk_rating", "HIGH")),
        phones=[ra.get("phone")] if ra.get("phone") else [],
        address=SARAddress(country="US"),
    )

    # Map raw transactions
    sar_transactions = []
    for txn in ra.get("raw_transactions", [])[:20]:
        sar_transactions.append(SARTransaction(
            transactionId=txn.get("transactionId", str(uuid.uuid4())),
            transactionDate=txn.get("timestamp", datetime.utcnow().isoformat()),
            amount=txn.get("amount", 0.0),
            transactionType=txn.get("transactionType", "PURCHASE"),
            channel="RETAIL",
        ))

    # Validate activity categories
    valid_cats = {c.value for c in ActivityCategory}
    raw_cats = sar_fields.get("activity_categories", [ra.get("scenario_type", "STRUCTURING")])
    cats = [ActivityCategory(c) for c in raw_cats if c in valid_cats]
    if not cats:
        cats = [ActivityCategory.STRUCTURING]

    sar = FinCENSAR(
        filing=SARFiling(
            filingType=FilingType.INITIAL,
            filingDate=today,
        ),
        financialInstitution=SARFinancialInstitution(),
        subjects=[subject],
        transactions=sar_transactions,
        alerts=[SARAlert(
            alertId=alert.alertId if alert else str(uuid.uuid4()),
            alertType=alert.scenarioType.value if alert else "UNKNOWN",
            riskScore=int(ra.get("composite_risk_score", 80)),
            ruleTriggered=alert.scenarioId if alert else "N/A",
        )],
        case=SARCase(
            caseId=ra.get("case_id"),
            status="SAR_REVIEW",
            investigator="AML-AGENT-v1",
            openedDate=datetime.utcnow().isoformat(),
        ),
        suspiciousActivity=SuspiciousActivity(
            activityCategories=cats,
            activityStartDate=ninety_ago,
            activityEndDate=today,
            totalAmount=ra.get("total_cash_amount"),
            structuringIndicators=sar_fields.get("structuring_indicators", {}),
        ),
        narrative=SARNarrative(
            summary=sar_fields.get("narrative_summary", ""),
            analystAssessment=sar_fields.get("analyst_assessment", ""),
            recommendedAction=sar_fields.get("recommended_action", ""),
        ),
        audit=SARAudit(
            createdBy="AML-AGENT-v1",
            createdDate=datetime.utcnow().isoformat(),
        ),
        status=SARStatus.PENDING_APPROVAL,
        walmart_case_id=ra.get("case_id"),
        walmart_alert_ids=[alert.alertId] if alert else [],
    )

    agent_state.draft_sar = sar
    agent_state.tool_executions.append({
        "node": "build_sar",
        "sar_id": sar.sarId,
        "status": sar.status,
        "subjects_count": len(sar.subjects),
        "transactions_count": len(sar.transactions),
    })

    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 6 – HITL Gate (Human-in-the-Loop)
# ─────────────────────────────────────────────────────────────────────────────

async def node_hitl_gate(state: dict) -> dict:
    """Block and present SAR to human approver before submission."""
    agent_state = AgentState(**state)
    sar = agent_state.draft_sar
    if not sar:
        agent_state.errors.append("No draft SAR available for HITL review.")
        return agent_state.model_dump()

    ra = agent_state.risk_assessment
    req = create_approval_request(
        session_id=agent_state.session_id,
        sar=sar,
        risk_summary=ra,
        agent_recommendation=(
            f"RECOMMEND FILE SAR — Composite risk {ra.get('composite_risk_score', 'N/A')}, "
            f"Typology: {ra.get('primary_typology', 'N/A')}, "
            f"Sanctions: {'HIT' if ra.get('sanctions_hit') else 'CLEAR'}"
        ),
    )

    response = await wait_for_approval(req.approval_id)

    agent_state.approval_decision = response.decision
    agent_state.approval_comments = response.comments
    agent_state.approver_id = response.approver_id

    if response.decision == ApprovalDecision.APPROVED:
        sar.status = SARStatus.APPROVED
        sar.approval = type(sar.approval)( # SARApproval
            approvedBy=response.approver_id,
            approvalDate=response.decided_at,
        ) if sar.approval is not None else None
        # Re-create approval properly
        from config import SARApproval
        sar.approval = SARApproval(
            approvedBy=response.approver_id,
            approvalDate=response.decided_at,
        )
    else:
        sar.status = SARStatus.REJECTED

    agent_state.draft_sar = sar
    agent_state.tool_executions.append({
        "node": "hitl_gate",
        "approval_id": req.approval_id,
        "decision": response.decision.value,
        "approver": response.approver_id,
        "decided_at": response.decided_at,
    })

    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 7 – Submit SAR
# ─────────────────────────────────────────────────────────────────────────────

async def node_submit_sar(state: dict) -> dict:
    """Submit approved SAR to FinCEN BSA E-Filing system."""
    agent_state = AgentState(**state)
    sar = agent_state.draft_sar

    if not sar or sar.status != SARStatus.APPROVED:
        agent_state.tool_executions.append({
            "node": "submit_sar",
            "skipped": True,
            "reason": "SAR not approved",
        })
        return agent_state.model_dump()

    # Simulate FinCEN submission (in production: real HTTPS call)
    bsa_tracking = f"BSA-{uuid.uuid4().hex[:10].upper()}"
    sar.bsaTrackingId = bsa_tracking
    sar.status = SARStatus.SUBMITTED
    sar.audit.lastUpdatedBy = "AML-AGENT-v1"
    sar.audit.lastUpdatedDate = datetime.utcnow().isoformat()

    agent_state.submission_result = {
        "submitted": True,
        "bsa_tracking_id": bsa_tracking,
        "submitted_at": datetime.utcnow().isoformat(),
        "fincen_endpoint": settings.fincen_endpoint,
        "sar_id": sar.sarId,
    }
    agent_state.draft_sar = sar

    agent_state.tool_executions.append({
        "node": "submit_sar",
        "bsa_tracking_id": bsa_tracking,
        "submitted": True,
    })

    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Node 8 – Close Case
# ─────────────────────────────────────────────────────────────────────────────

def node_close_case(state: dict) -> dict:
    """Update case management system and write audit trail."""
    agent_state = AgentState(**state)
    ra = agent_state.risk_assessment
    sar = agent_state.draft_sar

    tools = {t.name: t for t in get_mcp_tools()}

    # Update case status
    if ra.get("case_id"):
        tools["mcp_case_management"].invoke({
            "action": "update_case",
            "case_id": ra["case_id"],
            "status": "CLOSED" if sar and sar.status == SARStatus.SUBMITTED else "CLOSED",
            "notes": (
                f"SAR {'submitted' if sar and sar.status == SARStatus.SUBMITTED else 'rejected'}. "
                f"BSA Tracking: {agent_state.submission_result.get('bsa_tracking_id', 'N/A')}. "
                f"Approved by: {agent_state.approver_id}."
            ),
        })

    agent_state.tool_executions.append({
        "node": "close_case",
        "case_id": ra.get("case_id"),
        "final_sar_status": sar.status.value if sar else "N/A",
        "completed_at": datetime.utcnow().isoformat(),
    })

    return agent_state.model_dump()

# ─────────────────────────────────────────────────────────────────────────────
# Conditional edge: file SAR or close with no-SAR
# ─────────────────────────────────────────────────────────────────────────────

def should_file_sar(state: dict) -> Literal["build_sar", "close_case"]:
    ra = state.get("risk_assessment", {})
    decision = ra.get("final_decision", "NO_SAR")
    return "build_sar" if decision == "FILE_SAR" else "close_case"


def should_submit(state: dict) -> Literal["submit_sar", "close_case"]:
    sar_data = state.get("draft_sar")
    if not sar_data:
        return "close_case"
    # Handle dict or model
    status = sar_data.get("status") if isinstance(sar_data, dict) else sar_data.status
    return "submit_sar" if status == SARStatus.APPROVED.value or status == SARStatus.APPROVED else "close_case"

# ─────────────────────────────────────────────────────────────────────────────
# Build the LangGraph
# ─────────────────────────────────────────────────────────────────────────────

def build_aml_graph() -> StateGraph:
    graph = StateGraph(dict)

    graph.add_node("ingest_alert", node_ingest_alert)
    graph.add_node("gather_intelligence", node_gather_intelligence)
    graph.add_node("assess_risk", node_assess_risk)
    graph.add_node("decide_sar", node_decide_sar)
    graph.add_node("build_sar", node_build_sar)
    graph.add_node("hitl_gate", node_hitl_gate)
    graph.add_node("submit_sar", node_submit_sar)
    graph.add_node("close_case", node_close_case)

    graph.set_entry_point("ingest_alert")

    graph.add_edge("ingest_alert", "gather_intelligence")
    graph.add_edge("gather_intelligence", "assess_risk")
    graph.add_edge("assess_risk", "decide_sar")
    graph.add_conditional_edges("decide_sar", should_file_sar)
    graph.add_edge("build_sar", "hitl_gate")
    graph.add_conditional_edges("hitl_gate", should_submit)
    graph.add_edge("submit_sar", "close_case")
    graph.add_edge("close_case", END)

    return graph.compile()

# ─────────────────────────────────────────────────────────────────────────────
# Public runner
# ─────────────────────────────────────────────────────────────────────────────

async def run_aml_agent(alert: WalmartAlert) -> AgentState:
    """Entry point: run the full AML agent pipeline for a given alert."""
    import os
    os.makedirs(settings.sar_storage_path, exist_ok=True)

    initial_state = AgentState(alert=alert).model_dump()
    graph = build_aml_graph()
    final_state = await graph.ainvoke(initial_state)
    result = AgentState(**final_state)

    # Persist SAR JSON to disk
    if result.draft_sar:
        sar_path = f"{settings.sar_storage_path}/{result.draft_sar.sarId}.json"
        with open(sar_path, "w") as f:
            f.write(result.draft_sar.model_dump_json(indent=2))

    return result
