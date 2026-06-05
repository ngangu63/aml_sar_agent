"""
mcp_servers/tools.py
────────────────────
Seven MCP (Model Context Protocol) servers exposed as LangChain StructuredTools.

MCP-1  TransactionIntelligenceMCP  – fetch & analyse transactions
MCP-2  Customer360MCP              – customer profile & history
MCP-3  RiskScoringMCP             – real-time risk scoring
MCP-4  CaseManagementMCP          – open/update cases & tasks
MCP-5  SanctionsScreeningMCP      – OFAC / SDN / EU sanctions
MCP-6  WatchlistMCP               – internal watchlist & PEPs
MCP-7  NetworkAnalysisMCP         – entity graph & link analysis
"""
from __future__ import annotations
from dotenv import load_dotenv

load_dotenv()
import json
import random
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional, Type

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

# ─────────────────────────────────────────────────────────────────────────────
# Input schemas (Pydantic v2 for LangChain 1.3.x)
# ─────────────────────────────────────────────────────────────────────────────

class TransactionQueryInput(BaseModel):
    customer_id: str = Field(description="Walmart customer ID")
    days_back: int = Field(default=90, description="Number of days to look back")
    min_amount: float = Field(default=0.0, description="Minimum transaction amount filter")

class CustomerProfileInput(BaseModel):
    customer_id: str = Field(description="Walmart customer ID")
    include_linked_parties: bool = Field(default=True)

class RiskScoringInput(BaseModel):
    customer_id: str = Field(description="Customer ID to score")
    transaction_ids: list[str] = Field(default_factory=list)
    scenario_type: str = Field(description="AML scenario type")

class CaseManagementInput(BaseModel):
    action: str = Field(description="Action: create_case | update_case | get_case | add_task")
    case_id: Optional[str] = Field(default=None)
    customer_id: Optional[str] = Field(default=None)
    priority: Optional[str] = Field(default="HIGH")
    status: Optional[str] = Field(default=None)
    notes: Optional[str] = Field(default=None)

class SanctionsScreeningInput(BaseModel):
    first_name: Optional[str] = Field(default=None)
    last_name: Optional[str] = Field(default=None)
    dob: Optional[str] = Field(default=None)
    country: Optional[str] = Field(default=None)
    tax_id: Optional[str] = Field(default=None)

class WatchlistInput(BaseModel):
    customer_id: str
    first_name: Optional[str] = Field(default=None)
    last_name: Optional[str] = Field(default=None)

class NetworkAnalysisInput(BaseModel):
    customer_id: str = Field(description="Seed customer ID for graph traversal")
    max_hops: int = Field(default=2, description="Graph traversal depth")

# ─────────────────────────────────────────────────────────────────────────────
# MCP-1: Transaction Intelligence
# ─────────────────────────────────────────────────────────────────────────────

def _run_transaction_intelligence(
    customer_id: str,
    days_back: int = 90,
    min_amount: float = 0.0,
) -> str:
    """Fetch transaction history and compute AML pattern metrics."""
    # Simulated MCP response (in production: HTTP call to MCP server)
    base_date = datetime.utcnow()
    transactions = []
    total_cash = 0.0
    for i in range(random.randint(8, 20)):
        amount = round(random.uniform(800, 9800), 2)
        if amount >= min_amount:
            pmt = random.choice(["CASH", "CASH", "CASH", "CARD", "GIFT_CARD"])
            if pmt == "CASH":
                total_cash += amount
            transactions.append({
                "transactionId": f"TXN-{uuid.uuid4().hex[:8].upper()}",
                "amount": amount,
                "paymentMethod": pmt,
                "transactionType": random.choice(["PURCHASE", "MONEY_ORDER", "GIFT_CARD_PURCHASE"]),
                "timestamp": (base_date - timedelta(days=random.randint(0, days_back))).isoformat(),
                "storeId": f"WMT-{random.randint(100, 999)}",
            })

    stores_used = list({t["storeId"] for t in transactions})
    result = {
        "mcp_server": "TransactionIntelligenceMCP",
        "customer_id": customer_id,
        "period_days": days_back,
        "transaction_count": len(transactions),
        "total_cash_amount": round(total_cash, 2),
        "transactions": transactions[:10],  # top 10
        "aml_flags": {
            "structuring_detected": total_cash > 8000 and len(transactions) > 5,
            "multiple_stores": len(stores_used) > 3,
            "daily_cash_max": round( max([t["amount"] for t in transactions if t["paymentMethod"] == "CASH"],default=0,), 2,),
            "stores_visited": stores_used,
        },
    }
    return json.dumps(result, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# MCP-2: Customer 360
# ─────────────────────────────────────────────────────────────────────────────

def _run_customer360(customer_id: str, include_linked_parties: bool = True) -> str:
    """Retrieve full Customer 360 profile from Walmart CRM."""
    profile = {
        "mcp_server": "Customer360MCP",
        "customerId": customer_id,
        "partyId": f"PARTY-{customer_id}",
        "firstName": random.choice(["James", "Maria", "Robert", "Linda", "Carlos"]),
        "lastName": random.choice(["Smith", "Johnson", "Rodriguez", "Williams", "Lee"]),
        "dob": "1978-04-15",
        "phone": f"+1-555-{random.randint(1000,9999)}",
        "email": f"user_{customer_id.lower()}@email.com",
        "occupation": random.choice(["Contractor", "Retail Worker", "Self-Employed", "Unknown"]),
        "riskRating": random.choice(["HIGH", "HIGH", "CRITICAL"]),
        "riskScore": round(random.uniform(70, 98), 1),
        "totalSpend12Months": round(random.uniform(15000, 120000), 2),
        "cashPurchases12Months": round(random.uniform(10000, 90000), 2),
        "giftCardPurchases12Months": round(random.uniform(2000, 30000), 2),
        "totalReturns12Months": round(random.uniform(500, 8000), 2),
        "storesVisited": [f"WMT-{i}" for i in random.sample(range(100, 999), random.randint(4, 12))],
        "memberSince": "2018-03-12",
        "lastReviewDate": "2024-11-01",
    }
    if include_linked_parties:
        profile["linkedParties"] = [f"PARTY-{uuid.uuid4().hex[:6].upper()}" for _ in range(random.randint(1, 4))]
    return json.dumps(profile, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# MCP-3: Risk Scoring
# ─────────────────────────────────────────────────────────────────────────────

def _run_risk_scoring(
    customer_id: str,
    transaction_ids: list[str] = None,
    scenario_type: str = "STRUCTURING",
) -> str:
    """Run real-time ML risk scoring against AML scenarios."""
    structuring_score = round(random.uniform(65, 99), 1)
    threshold_score = round(random.uniform(60, 95), 1)
    network_score = round(random.uniform(40, 85), 1)
    composite = round((structuring_score * 0.4 + threshold_score * 0.35 + network_score * 0.25), 1)

    result = {
        "mcp_server": "RiskScoringMCP",
        "customer_id": customer_id,
        "scenario_type": scenario_type,
        "model_version": "AML-ML-v3.2",
        "scores": {
            "structuring_score": structuring_score,
            "threshold_avoidance_score": threshold_score,
            "network_risk_score": network_score,
            "composite_risk_score": composite,
        },
        "risk_band": "HIGH" if composite >= 75 else "MEDIUM",
        "reason_codes": [
            "RC001: Cash transactions near $10K threshold",
            "RC002: Multiple stores within 48h",
            "RC003: Transaction velocity spike",
            "RC004: Occupation inconsistent with spending",
        ],
        "recommendation": "ESCALATE_TO_SAR" if composite >= 80 else "CONTINUE_MONITORING",
        "scored_at": datetime.utcnow().isoformat(),
    }
    return json.dumps(result, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# MCP-4: Case Management
# ─────────────────────────────────────────────────────────────────────────────

def _run_case_management(
    action: str,
    case_id: Optional[str] = None,
    customer_id: Optional[str] = None,
    priority: Optional[str] = "HIGH",
    status: Optional[str] = None,
    notes: Optional[str] = None,
) -> str:
    """Create, update, or query AML investigation cases."""
    if action == "create_case":
        new_case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"
        result = {
            "mcp_server": "CaseManagementMCP",
            "action": "create_case",
            "caseId": new_case_id,
            "customerId": customer_id,
            "priority": priority,
            "status": "OPEN",
            "investigator": "AML-AGENT-AUTO",
            "openedDate": datetime.utcnow().isoformat(),
            "workflowId": f"WF-{uuid.uuid4().hex[:6].upper()}",
        }
    elif action == "update_case":
        result = {
            "mcp_server": "CaseManagementMCP",
            "action": "update_case",
            "caseId": case_id,
            "status": status or "INVESTIGATING",
            "notes": notes,
            "updatedAt": datetime.utcnow().isoformat(),
        }
    elif action == "get_case":
        result = {
            "mcp_server": "CaseManagementMCP",
            "action": "get_case",
            "caseId": case_id,
            "status": "SAR_REVIEW",
            "priority": priority,
            "investigator": "john.doe@walmart.com",
            "openedDate": (datetime.utcnow() - timedelta(days=5)).isoformat(),
        }
    else:  # add_task
        result = {
            "mcp_server": "CaseManagementMCP",
            "action": "add_task",
            "caseId": case_id,
            "taskId": f"TASK-{uuid.uuid4().hex[:6].upper()}",
            "assignedTo": "compliance-team@walmart.com",
            "status": "PENDING",
        }
    return json.dumps(result, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# MCP-5: Sanctions Screening
# ─────────────────────────────────────────────────────────────────────────────

def _run_sanctions_screening(
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
    dob: Optional[str] = None,
    country: Optional[str] = None,
    tax_id: Optional[str] = None,
) -> str:
    """Screen subject against OFAC SDN list, EU sanctions, UN consolidated list."""
    # 10% hit rate in simulation
    hit = random.random() < 0.10
    result = {
        "mcp_server": "SanctionsScreeningMCP",
        "screened_name": f"{first_name} {last_name}",
        "lists_checked": ["OFAC_SDN", "EU_CONSOLIDATED", "UN_CONSOLIDATED", "HM_TREASURY", "INTERPOL"],
        "hit": hit,
        "matches": [
            {
                "list": "OFAC_SDN",
                "match_score": 0.92,
                "entity_name": f"{last_name}, {first_name}",
                "program": "IRAN",
                "uid": "SDN-12345",
            }
        ] if hit else [],
        "screened_at": datetime.utcnow().isoformat(),
        "screening_id": f"SCRN-{uuid.uuid4().hex[:8].upper()}",
    }
    return json.dumps(result, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# MCP-6: Watchlist
# ─────────────────────────────────────────────────────────────────────────────

def _run_watchlist(
    customer_id: str,
    first_name: Optional[str] = None,
    last_name: Optional[str] = None,
) -> str:
    """Check internal Walmart watchlist, PEPs, and adverse media."""
    on_list = random.random() < 0.15
    result = {
        "mcp_server": "WatchlistMCP",
        "customer_id": customer_id,
        "internal_watchlist": on_list,
        "pep_match": random.random() < 0.05,
        "adverse_media": random.random() < 0.12,
        "watchlist_categories": ["HIGH_CASH_CUSTOMER", "PRIOR_SAR_SUBJECT"] if on_list else [],
        "prior_sars": random.randint(0, 2) if on_list else 0,
        "prior_ctrs": random.randint(0, 5),
        "checked_at": datetime.utcnow().isoformat(),
    }
    return json.dumps(result, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# MCP-7: Network Analysis
# ─────────────────────────────────────────────────────────────────────────────

def _run_network_analysis(customer_id: str, max_hops: int = 2) -> str:
    """Graph traversal to uncover shared devices, addresses, and money rings."""
    linked = [f"CUST-{uuid.uuid4().hex[:6].upper()}" for _ in range(random.randint(2, 6))]
    result = {
        "mcp_server": "NetworkAnalysisMCP",
        "seed_customer": customer_id,
        "hops": max_hops,
        "total_nodes": len(linked) + 1,
        "total_edges": random.randint(3, 10),
        "linked_customers": linked,
        "shared_attributes": {
            "shared_device": random.random() < 0.4,
            "shared_address": random.random() < 0.3,
            "shared_phone": random.random() < 0.2,
        },
        "ring_detected": random.random() < 0.25,
        "ring_members": linked[:3] if random.random() < 0.25 else [],
        "graph_risk_score": round(random.uniform(50, 95), 1),
        "analysed_at": datetime.utcnow().isoformat(),
    }
    return json.dumps(result, indent=2)

# ─────────────────────────────────────────────────────────────────────────────
# Assemble LangChain StructuredTools
# ─────────────────────────────────────────────────────────────────────────────

def get_mcp_tools() -> list[StructuredTool]:
    return [
        StructuredTool.from_function(
            func=_run_transaction_intelligence,
            name="mcp_transaction_intelligence",
            description=(
                "MCP-1 TransactionIntelligenceMCP: Fetch and analyse a customer's "
                "transaction history for AML patterns including structuring, "
                "threshold avoidance, and cash velocity. Returns transaction list "
                "and AML flags."
            ),
            args_schema=TransactionQueryInput,
        ),
        StructuredTool.from_function(
            func=_run_customer360,
            name="mcp_customer360",
            description=(
                "MCP-2 Customer360MCP: Retrieve comprehensive Customer 360 profile "
                "including demographics, risk rating, 12-month spend, cash purchases, "
                "gift card activity, stores visited, and linked parties."
            ),
            args_schema=CustomerProfileInput,
        ),
        StructuredTool.from_function(
            func=_run_risk_scoring,
            name="mcp_risk_scoring",
            description=(
                "MCP-3 RiskScoringMCP: Run real-time ML-based AML risk scoring. "
                "Returns composite risk score, structuring score, threshold avoidance "
                "score, reason codes, and SAR recommendation."
            ),
            args_schema=RiskScoringInput,
        ),
        StructuredTool.from_function(
            func=_run_case_management,
            name="mcp_case_management",
            description=(
                "MCP-4 CaseManagementMCP: Create, update, or retrieve AML investigation "
                "cases and workflow tasks. Actions: create_case, update_case, get_case, add_task."
            ),
            args_schema=CaseManagementInput,
        ),
        StructuredTool.from_function(
            func=_run_sanctions_screening,
            name="mcp_sanctions_screening",
            description=(
                "MCP-5 SanctionsScreeningMCP: Screen subjects against OFAC SDN list, "
                "EU Consolidated List, UN Consolidated List, HM Treasury, and INTERPOL. "
                "Returns hit/no-hit with match details."
            ),
            args_schema=SanctionsScreeningInput,
        ),
        StructuredTool.from_function(
            func=_run_watchlist,
            name="mcp_watchlist",
            description=(
                "MCP-6 WatchlistMCP: Check Walmart internal watchlist, PEP (Politically "
                "Exposed Person) database, and adverse media for a customer. Returns "
                "watchlist status, prior SAR/CTR count, and categories."
            ),
            args_schema=WatchlistInput,
        ),
        StructuredTool.from_function(
            func=_run_network_analysis,
            name="mcp_network_analysis",
            description=(
                "MCP-7 NetworkAnalysisMCP: Perform entity graph traversal to detect "
                "shared devices, addresses, money rings, and linked suspicious customers. "
                "Returns graph metrics and ring detection results."
            ),
            args_schema=NetworkAnalysisInput,
        ),
    ]
