"""
config.py – central configuration and shared Pydantic models
derived from retailWalmartSchema.json and FinCEN_SAR.json
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, date
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────────────────────────────────────
# Settings
# ─────────────────────────────────────────────────────────────────────────────

class Settings(BaseModel):
    openai_api_key: str = Field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = Field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-4o"))
    hitl_timeout: int = int(os.getenv("HITL_TIMEOUT_SECONDS", "300"))
    hitl_auto_approve: bool = os.getenv("HITL_AUTO_APPROVE", "false").lower() == "true"
    sar_storage_path: str = os.getenv("SAR_STORAGE_PATH", "./sar_output")
    fincen_endpoint: str = os.getenv("FINCEN_SUBMIT_ENDPOINT", "https://mock-fincen/api/sar")
    app_env: str = os.getenv("APP_ENV", "development")

settings = Settings()

# ─────────────────────────────────────────────────────────────────────────────
# Enums (from both schemas)
# ─────────────────────────────────────────────────────────────────────────────

class RiskRating(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"

class TransactionType(str, Enum):
    PURCHASE = "PURCHASE"
    RETURN = "RETURN"
    EXCHANGE = "EXCHANGE"
    GIFT_CARD_PURCHASE = "GIFT_CARD_PURCHASE"
    MONEY_ORDER = "MONEY_ORDER"
    WIRE_TRANSFER = "WIRE_TRANSFER"
    CASH_DEPOSIT = "CASH_DEPOSIT"

class PaymentMethod(str, Enum):
    CASH = "CASH"
    CARD = "CARD"
    CHECK = "CHECK"
    GIFT_CARD = "GIFT_CARD"

class ScenarioType(str, Enum):
    STRUCTURING = "STRUCTURING"
    THRESHOLD_AVOIDANCE = "THRESHOLD_AVOIDANCE"
    STORE_HOPPING = "STORE_HOPPING"
    SMURFING = "SMURFING"
    HIGH_RETURN_ACTIVITY = "HIGH_RETURN_ACTIVITY"
    GIFT_CARD_ABUSE = "GIFT_CARD_ABUSE"
    REPEATED_MERCHANDISE_PURCHASES = "REPEATED_MERCHANDISE_PURCHASES"
    HIGH_CASH_ACTIVITY = "HIGH_CASH_ACTIVITY"

class ActivityCategory(str, Enum):
    STRUCTURING = "STRUCTURING"
    THRESHOLD_AVOIDANCE = "THRESHOLD_AVOIDANCE"
    MONEY_LAUNDERING = "MONEY_LAUNDERING"
    FRAUD = "FRAUD"
    IDENTITY_THEFT = "IDENTITY_THEFT"
    TERRORIST_FINANCING = "TERRORIST_FINANCING"
    SANCTIONS_EVASION = "SANCTIONS_EVASION"
    HUMAN_TRAFFICKING = "HUMAN_TRAFFICKING"
    ELDER_FINANCIAL_ABUSE = "ELDER_FINANCIAL_ABUSE"
    CRYPTOCURRENCY_ABUSE = "CRYPTOCURRENCY_ABUSE"
    CYBERCRIME = "CYBERCRIME"
    TRADE_BASED_MONEY_LAUNDERING = "TRADE_BASED_MONEY_LAUNDERING"
    UNUSUAL_CASH_ACTIVITY = "UNUSUAL_CASH_ACTIVITY"
    SUSPICIOUS_WIRE_ACTIVITY = "SUSPICIOUS_WIRE_ACTIVITY"

class FilingType(str, Enum):
    INITIAL = "INITIAL"
    CORRECTED = "CORRECTED"
    CONTINUING_ACTIVITY = "CONTINUING_ACTIVITY"

class SARStatus(str, Enum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    SUBMITTED = "SUBMITTED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    REJECTED = "REJECTED"

class ApprovalDecision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PENDING = "PENDING"

# ─────────────────────────────────────────────────────────────────────────────
# Walmart Retail Models (from retailWalmartSchema.json)
# ─────────────────────────────────────────────────────────────────────────────

class WalmartTransaction(BaseModel):
    transactionId: str
    customerId: str
    storeId: str
    cashierId: Optional[str] = None
    transactionType: TransactionType
    amount: float
    currency: str = "USD"
    paymentMethod: PaymentMethod
    timestamp: str
    receiptNumber: Optional[str] = None
    deviceId: Optional[str] = None

class WalmartCustomer360(BaseModel):
    customerId: str
    partyId: str
    riskRating: RiskRating = RiskRating.LOW
    riskScore: float = 0.0
    totalSpend12Months: float = 0.0
    totalReturns12Months: float = 0.0
    cashPurchases12Months: float = 0.0
    giftCardPurchases12Months: float = 0.0
    storesVisited: list[str] = Field(default_factory=list)
    devicesUsed: list[str] = Field(default_factory=list)
    paymentMethods: list[str] = Field(default_factory=list)
    linkedParties: list[str] = Field(default_factory=list)
    lastReviewDate: Optional[str] = None

class WalmartPerson(BaseModel):
    partyId: str
    firstName: str
    lastName: str
    dob: Optional[str] = None
    ssn: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    occupation: Optional[str] = None

class WalmartStore(BaseModel):
    storeId: str
    storeNumber: str
    storeName: str
    address: str
    city: str
    state: str
    country: str = "US"

class AMLTransactionProfile(BaseModel):
    profileId: str
    customerId: str
    dailyCashAmount: float = 0.0
    weeklyCashAmount: float = 0.0
    monthlyCashAmount: float = 0.0
    giftCardVolume: float = 0.0
    returnVolume: float = 0.0
    structuringRiskScore: float = 0.0
    storeHoppingScore: float = 0.0
    thresholdAvoidanceScore: float = 0.0
    highRiskMerchandiseScore: float = 0.0

class WalmartAlert(BaseModel):
    alertId: str
    customerId: str
    scenarioId: str
    scenarioType: ScenarioType
    alertScore: float
    status: str = "OPEN"
    createdDate: str
    transactions: list[WalmartTransaction] = Field(default_factory=list)

# ─────────────────────────────────────────────────────────────────────────────
# FinCEN SAR Models (from FinCEN_SAR.json)
# ─────────────────────────────────────────────────────────────────────────────

class SARAddress(BaseModel):
    line1: Optional[str] = None
    line2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    postalCode: Optional[str] = None
    country: Optional[str] = "US"

class SARFiling(BaseModel):
    filingType: FilingType = FilingType.INITIAL
    filingDate: str = Field(default_factory=lambda: date.today().isoformat())
    priorSarReference: Optional[str] = None

class SARFinancialInstitution(BaseModel):
    institutionId: Optional[str] = "WMT-001"
    institutionName: str = "Walmart Inc."
    ein: Optional[str] = "71-0415188"
    branchId: Optional[str] = None
    regulator: Optional[str] = "FinCEN"
    address: Optional[SARAddress] = SARAddress(
        line1="702 SW 8th Street",
        city="Bentonville",
        state="AR",
        postalCode="72716",
        country="US"
    )

class SARSubject(BaseModel):
    subjectId: str
    subjectType: str = "PERSON"
    firstName: Optional[str] = None
    middleName: Optional[str] = None
    lastName: Optional[str] = None
    businessName: Optional[str] = None
    dateOfBirth: Optional[str] = None
    taxId: Optional[str] = None
    nationality: Optional[str] = None
    occupation: Optional[str] = None
    riskRating: Optional[RiskRating] = None
    address: Optional[SARAddress] = None
    phones: list[str] = Field(default_factory=list)

class SARTransaction(BaseModel):
    transactionId: str
    transactionDate: str
    amount: float
    currency: str = "USD"
    transactionType: Optional[str] = None
    channel: Optional[str] = "RETAIL"
    originCountry: Optional[str] = "US"
    destinationCountry: Optional[str] = "US"
    merchantCategory: Optional[str] = "RETAIL"

class SARAlert(BaseModel):
    alertId: Optional[str] = None
    alertType: Optional[str] = None
    riskScore: Optional[int] = None
    ruleTriggered: Optional[str] = None

class SARCase(BaseModel):
    caseId: Optional[str] = None
    status: Optional[str] = None
    investigator: Optional[str] = None
    openedDate: Optional[str] = None
    closedDate: Optional[str] = None

class SuspiciousActivity(BaseModel):
    activityCategories: list[ActivityCategory]
    activityStartDate: str
    activityEndDate: str
    totalAmount: Optional[float] = None
    structuringIndicators: Optional[dict[str, bool]] = None

class SARNarrative(BaseModel):
    summary: str
    analystAssessment: Optional[str] = None
    recommendedAction: Optional[str] = None

class SARApproval(BaseModel):
    approvedBy: Optional[str] = None
    approvalDate: Optional[str] = None

class SARAudit(BaseModel):
    createdBy: str = "AML-AGENT-v1"
    createdDate: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    lastUpdatedBy: Optional[str] = None
    lastUpdatedDate: Optional[str] = None

class FinCENSAR(BaseModel):
    """Complete FinCEN SAR aligned with FinCEN_SAR.json schema."""
    sarId: str = Field(default_factory=lambda: str(uuid.uuid4()))
    bsaTrackingId: Optional[str] = None
    filing: SARFiling = Field(default_factory=SARFiling)
    financialInstitution: SARFinancialInstitution = Field(default_factory=SARFinancialInstitution)
    subjects: list[SARSubject]
    accounts: list[dict] = Field(default_factory=list)
    transactions: list[SARTransaction] = Field(default_factory=list)
    alerts: list[SARAlert] = Field(default_factory=list)
    case: Optional[SARCase] = None
    suspiciousActivity: SuspiciousActivity
    lawEnforcementContact: Optional[dict] = None
    narrative: SARNarrative
    attachments: list[dict] = Field(default_factory=list)
    approval: Optional[SARApproval] = None
    audit: SARAudit = Field(default_factory=SARAudit)
    # Internal tracking fields
    status: SARStatus = SARStatus.DRAFT
    walmart_case_id: Optional[str] = None
    walmart_alert_ids: list[str] = Field(default_factory=list)

# ─────────────────────────────────────────────────────────────────────────────
# Agent State
# ─────────────────────────────────────────────────────────────────────────────

class AgentState(BaseModel):
    """Shared state flowing through the LangGraph agent."""
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    alert: Optional[WalmartAlert] = None
    customer: Optional[WalmartCustomer360] = None
    person: Optional[WalmartPerson] = None
    transactions: list[WalmartTransaction] = Field(default_factory=list)
    aml_profile: Optional[AMLTransactionProfile] = None
    sanctions_hit: bool = False
    watchlist_hit: bool = False
    network_analysis: dict[str, Any] = Field(default_factory=dict)
    risk_assessment: dict[str, Any] = Field(default_factory=dict)
    draft_sar: Optional[FinCENSAR] = None
    approval_decision: ApprovalDecision = ApprovalDecision.PENDING
    approval_comments: str = ""
    approver_id: str = ""
    submission_result: dict[str, Any] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    tool_executions: list[dict] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

# ─────────────────────────────────────────────────────────────────────────────
# HITL Approval Request/Response
# ─────────────────────────────────────────────────────────────────────────────

class ApprovalRequest(BaseModel):
    approval_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    sar: FinCENSAR
    risk_summary: dict[str, Any]
    agent_recommendation: str
    requested_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    timeout_seconds: int = 300

class ApprovalResponse(BaseModel):
    approval_id: str
    session_id: str
    decision: ApprovalDecision
    approver_id: str
    comments: str = ""
    decided_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
