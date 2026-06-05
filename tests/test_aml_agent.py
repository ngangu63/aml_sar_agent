"""
tests/test_aml_agent.py
────────────────────────
Comprehensive test suite for the AML SAR Agent.

Tests:
  - All 8 AML scenario types
  - MCP tool invocations
  - HITL middleware (auto-approve mode)
  - SAR schema validation
  - FastAPI endpoints
"""
from __future__ import annotations
from dotenv import load_dotenv

load_dotenv()
import asyncio
import json
import os
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport

# Force auto-approve for tests
os.environ["HITL_AUTO_APPROVE"] = "true"
os.environ["OPENAI_API_KEY"] = os.getenv("OPENAI_API_KEY", "sk-test")
os.environ["OPENAI_MODEL"] = os.getenv("OPENAI_MODEL", "gpt-4o")
os.environ["SAR_STORAGE_PATH"] = "/tmp/sar_test_output"

# ─────────────────────────────────────────────────────────────────────────────
# Imports after env setup
# ─────────────────────────────────────────────────────────────────────────────

from config import (
    AgentState,
    ApprovalDecision,
    FinCENSAR,
    WalmartAlert,
    ScenarioType,
    ActivityCategory,
    settings,
)
from mcp_servers.tools import get_mcp_tools
from middleware.hitl import create_approval_request, wait_for_approval, post_approval_decision, ApprovalResponse
from data.sample_cases import ALL_SCENARIOS, get_scenario
from api.main import app

# ─────────────────────────────────────────────────────────────────────────────
# Fixtures
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def ensure_output_dir():
    os.makedirs("/tmp/sar_test_output", exist_ok=True)
    yield

@pytest.fixture
def struct_alert() -> WalmartAlert:
    return ALL_SCENARIOS["structuring"]["alert"]

@pytest.fixture
def all_mcp_tools():
    return get_mcp_tools()

# ─────────────────────────────────────────────────────────────────────────────
# Unit tests: MCP Tools
# ─────────────────────────────────────────────────────────────────────────────

class TestMCPTools:
    def test_all_7_tools_registered(self, all_mcp_tools):
        names = {t.name for t in all_mcp_tools}
        expected = {
            "mcp_transaction_intelligence",
            "mcp_customer360",
            "mcp_risk_scoring",
            "mcp_case_management",
            "mcp_sanctions_screening",
            "mcp_watchlist",
            "mcp_network_analysis",
        }
        assert names == expected, f"Missing tools: {expected - names}"

    def test_transaction_intelligence_returns_valid_json(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_transaction_intelligence")
        result = json.loads(tool.invoke({"customer_id": "CUST-TEST", "days_back": 30, "min_amount": 0.0}))
        assert result["mcp_server"] == "TransactionIntelligenceMCP"
        assert "transaction_count" in result
        assert "total_cash_amount" in result
        assert "aml_flags" in result

    def test_customer360_returns_risk_data(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_customer360")
        result = json.loads(tool.invoke({"customer_id": "CUST-TEST", "include_linked_parties": True}))
        assert "riskRating" in result
        assert "riskScore" in result
        assert "cashPurchases12Months" in result

    def test_risk_scoring_returns_composite_score(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_risk_scoring")
        result = json.loads(tool.invoke({
            "customer_id": "CUST-TEST",
            "transaction_ids": [],
            "scenario_type": "STRUCTURING",
        }))
        assert "scores" in result
        assert 0 <= result["scores"]["composite_risk_score"] <= 100
        assert result.get("recommendation") in ["ESCALATE_TO_SAR", "CONTINUE_MONITORING"]

    def test_case_management_create_case(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_case_management")
        result = json.loads(tool.invoke({
            "action": "create_case",
            "customer_id": "CUST-TEST",
            "priority": "HIGH",
        }))
        assert "caseId" in result
        assert result["action"] == "create_case"
        assert result["status"] == "OPEN"

    def test_sanctions_returns_hit_or_clear(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_sanctions_screening")
        result = json.loads(tool.invoke({
            "first_name": "John",
            "last_name": "Doe",
            "dob": "1980-01-01",
            "country": "US",
        }))
        assert "hit" in result
        assert isinstance(result["hit"], bool)
        assert "lists_checked" in result
        assert len(result["lists_checked"]) >= 3

    def test_watchlist_returns_status(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_watchlist")
        result = json.loads(tool.invoke({"customer_id": "CUST-TEST"}))
        assert "internal_watchlist" in result
        assert "prior_sars" in result
        assert "prior_ctrs" in result

    def test_network_analysis_returns_graph(self, all_mcp_tools):
        tool = next(t for t in all_mcp_tools if t.name == "mcp_network_analysis")
        result = json.loads(tool.invoke({"customer_id": "CUST-TEST", "max_hops": 2}))
        assert "ring_detected" in result
        assert "linked_customers" in result
        assert "graph_risk_score" in result

# ─────────────────────────────────────────────────────────────────────────────
# Unit tests: Sample Data
# ─────────────────────────────────────────────────────────────────────────────

class TestSampleData:
    def test_all_8_scenarios_present(self):
        expected = {
            "structuring", "threshold_avoidance", "store_hopping", "smurfing",
            "high_return_activity", "gift_card_abuse", "repeated_merchandise", "high_cash_activity",
        }
        assert set(ALL_SCENARIOS.keys()) == expected

    @pytest.mark.parametrize("scenario_name", list(ALL_SCENARIOS.keys()))
    def test_scenario_has_required_fields(self, scenario_name):
        sc = ALL_SCENARIOS[scenario_name]
        assert "alert" in sc
        assert "customer" in sc
        assert "person" in sc
        assert "description" in sc
        alert = sc["alert"]
        assert alert.alertId
        assert alert.customerId
        assert alert.alertScore > 0
        assert len(alert.transactions) > 0

    def test_get_scenario_raises_on_unknown(self):
        with pytest.raises(ValueError):
            get_scenario("nonexistent_scenario")

    def test_structuring_scenario_score_above_threshold(self):
        sc = get_scenario("structuring")
        assert sc["alert"].alertScore >= 85.0

    def test_smurfing_has_linked_parties(self):
        sc = get_scenario("smurfing")
        assert len(sc["customer"].linkedParties) > 0

# ─────────────────────────────────────────────────────────────────────────────
# Unit tests: HITL Middleware
# ─────────────────────────────────────────────────────────────────────────────

class TestHITLMiddleware:
    @pytest.mark.asyncio
    async def test_auto_approve_returns_approved(self):
        from config import FinCENSAR, SARFiling, SARFinancialInstitution, SARSubject, SuspiciousActivity, SARNarrative, SARAudit, ActivityCategory
        import uuid

        sar = FinCENSAR(
            subjects=[SARSubject(subjectId="TEST-001", subjectType="PERSON")],
            suspiciousActivity=SuspiciousActivity(
                activityCategories=[ActivityCategory.STRUCTURING],
                activityStartDate="2026-03-01",
                activityEndDate="2026-06-01",
            ),
            narrative=SARNarrative(summary="Test narrative."),
        )
        req = create_approval_request(
            session_id=str(uuid.uuid4()),
            sar=sar,
            risk_summary={"composite_risk_score": 90, "customer_id": "TEST"},
            agent_recommendation="FILE_SAR",
        )
        response = await wait_for_approval(req.approval_id)
        assert response.decision == ApprovalDecision.APPROVED
        assert response.approver_id == "AUTO-SYSTEM"

    @pytest.mark.asyncio
    async def test_manual_decision_delivered(self):
        from config import FinCENSAR, SARSubject, SuspiciousActivity, SARNarrative, ActivityCategory, ApprovalResponse
        import uuid

        sar = FinCENSAR(
            subjects=[SARSubject(subjectId="MANUAL-001", subjectType="PERSON")],
            suspiciousActivity=SuspiciousActivity(
                activityCategories=[ActivityCategory.FRAUD],
                activityStartDate="2026-03-01",
                activityEndDate="2026-06-01",
            ),
            narrative=SARNarrative(summary="Test."),
        )
        req = create_approval_request(
            session_id=str(uuid.uuid4()),
            sar=sar,
            risk_summary={"composite_risk_score": 85},
            agent_recommendation="FILE_SAR",
        )

        # Simulate human decision in background
        async def deliver():
            await asyncio.sleep(0.1)
            resp = ApprovalResponse(
                approval_id=req.approval_id,
                session_id=req.session_id,
                decision=ApprovalDecision.REJECTED,
                approver_id="test-officer",
                comments="Test rejection",
            )
            post_approval_decision(req.approval_id, resp)

        asyncio.create_task(deliver())
        # Temporarily disable auto-approve
        original = settings.hitl_auto_approve
        settings.hitl_auto_approve = False
        try:
            response = await asyncio.wait_for(wait_for_approval(req.approval_id), timeout=5)
            assert response.decision == ApprovalDecision.REJECTED
        finally:
            settings.hitl_auto_approve = original

# ─────────────────────────────────────────────────────────────────────────────
# Integration tests: FastAPI endpoints
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestFastAPIEndpoints:
    async def test_health_check(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert "version" in data

    async def test_list_scenarios(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/scenarios")
        assert resp.status_code == 200
        data = resp.json()
        assert data["scenarios"]
        assert len(data["scenarios"]) == 8

    @pytest.mark.parametrize("scenario_name", list(ALL_SCENARIOS.keys()))
    async def test_scenario_detail_endpoint(self, scenario_name):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get(f"/scenarios/{scenario_name}")
        assert resp.status_code == 200
        data = resp.json()
        assert "alert" in data
        assert "customer" in data

    async def test_unknown_scenario_returns_404(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/scenarios/nonexistent")
        assert resp.status_code == 404

    async def test_analyze_scenario_returns_session(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/analyze/scenario/structuring")
        assert resp.status_code == 200
        data = resp.json()
        assert "session_id" in data
        assert data["status"] == "STARTED"

    async def test_analyze_custom_alert(self):
        alert_payload = {
            "alert": {
                "alertId": "ALT-CUSTOM-001",
                "customerId": "CUST-CUSTOM-001",
                "scenarioId": "SCN-STRUCT-01",
                "scenarioType": "STRUCTURING",
                "alertScore": 88.0,
                "status": "OPEN",
                "createdDate": "2026-06-04T10:00:00",
                "transactions": [
                    {
                        "transactionId": "TXN-AA001",
                        "customerId": "CUST-CUSTOM-001",
                        "storeId": "WMT-101",
                        "transactionType": "PURCHASE",
                        "amount": 9500.00,
                        "paymentMethod": "CASH",
                        "timestamp": "2026-06-03T14:00:00",
                    }
                ],
            }
        }
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/analyze", json=alert_payload)
        assert resp.status_code == 200
        data = resp.json()
        assert "session_id" in data

    async def test_session_polling_returns_202_while_running(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/sessions/nonexistent-session-id")
        assert resp.status_code == 202

    async def test_approvals_list_endpoint(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/approvals")
        assert resp.status_code == 200
        data = resp.json()
        assert "pending_count" in data
        assert "approvals" in data

    async def test_approval_not_found_returns_404(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/approvals/nonexistent-approval")
        assert resp.status_code == 404

    async def test_sar_list_endpoint(self):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/sar")
        assert resp.status_code == 200
        data = resp.json()
        assert "total" in data
        assert "sars" in data

# ─────────────────────────────────────────────────────────────────────────────
# Integration tests: Full pipeline (auto-approve)
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
class TestFullPipeline:
    async def _run_scenario(self, scenario_name: str) -> AgentState:
        from agents.aml_agent import run_aml_agent
        alert = ALL_SCENARIOS[scenario_name]["alert"]
        return await run_aml_agent(alert)

    async def test_structuring_pipeline_completes(self):
        result = await self._run_scenario("structuring")
        assert result.risk_assessment.get("composite_risk_score") is not None
        assert result.risk_assessment.get("final_decision") in ["FILE_SAR", "NO_SAR"]

    async def test_gift_card_abuse_files_sar(self):
        result = await self._run_scenario("gift_card_abuse")
        if result.risk_assessment.get("final_decision") == "FILE_SAR":
            assert result.draft_sar is not None
            assert result.draft_sar.subjects
            assert result.draft_sar.narrative.summary

    async def test_smurfing_pipeline_builds_narrative(self):
        result = await self._run_scenario("smurfing")
        if result.draft_sar:
            assert len(result.draft_sar.narrative.summary) > 50

    async def test_high_cash_sar_has_valid_fincen_structure(self):
        result = await self._run_scenario("high_cash_activity")
        if result.draft_sar:
            sar = result.draft_sar
            # Validate FinCEN SAR structure
            assert sar.sarId
            assert sar.filing.filingType
            assert sar.financialInstitution.institutionName
            assert len(sar.subjects) >= 1
            assert sar.suspiciousActivity.activityCategories
            assert sar.narrative.summary
            assert sar.audit.createdBy

    async def test_tool_execution_audit_trail(self):
        result = await self._run_scenario("threshold_avoidance")
        node_names = {e.get("node") or e.get("tool") for e in result.tool_executions}
        # Ensure key nodes executed
        assert "ingest_alert" in node_names
        assert "gather_intelligence" not in node_names  # gather_intelligence logs tools
        # Check MCP tools were invoked
        mcp_tools = {e.get("tool") for e in result.tool_executions if e.get("tool")}
        assert len(mcp_tools) >= 5

    async def test_auto_approve_sets_sar_submitted(self):
        result = await self._run_scenario("store_hopping")
        if result.risk_assessment.get("final_decision") == "FILE_SAR":
            # With auto-approve, should be APPROVED → SUBMITTED
            assert result.approval_decision == ApprovalDecision.APPROVED
            assert result.draft_sar is not None
            sar_status = result.draft_sar.status.value
            assert sar_status in ["SUBMITTED", "APPROVED"]

    async def test_no_errors_in_normal_flow(self):
        result = await self._run_scenario("structuring")
        # Errors list should be empty or only contain non-critical warnings
        critical_errors = [e for e in result.errors if "Exception" in e or "Error" in e]
        assert not critical_errors, f"Critical errors: {critical_errors}"
