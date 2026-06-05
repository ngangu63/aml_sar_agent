"""
data/sample_cases.py
─────────────────────
Sample input data covering all 8 Walmart AML scenario types:

  1. STRUCTURING              – cash just below $10K CTR threshold
  2. THRESHOLD_AVOIDANCE      – repeat $9,800 transactions
  3. STORE_HOPPING            – same-day cash across 7+ stores
  4. SMURFING                 – multiple individuals depositing for one account
  5. HIGH_RETURN_ACTIVITY     – mass returns without receipts for gift cards
  6. GIFT_CARD_ABUSE          – bulk gift card purchases with cash
  7. REPEATED_MERCHANDISE_PURCHASES – same high-value items repeatedly
  8. HIGH_CASH_ACTIVITY       – unexplained high cash volumes
"""
from __future__ import annotations

from datetime import datetime, timedelta
import uuid

from config import (
    WalmartAlert,
    WalmartTransaction,
    WalmartCustomer360,
    WalmartPerson,
    ScenarioType,
    TransactionType,
    PaymentMethod,
    RiskRating,
)

# ─────────────────────────────────────────────────────────────────────────────
# Helper
# ─────────────────────────────────────────────────────────────────────────────

def _ts(days_ago: int = 0, hours_ago: int = 0) -> str:
    dt = datetime.utcnow() - timedelta(days=days_ago, hours=hours_ago)
    return dt.isoformat()

def _txn(
    customer_id: str,
    amount: float,
    method: PaymentMethod = PaymentMethod.CASH,
    txn_type: TransactionType = TransactionType.PURCHASE,
    store_id: str = "WMT-101",
    days_ago: int = 0,
) -> WalmartTransaction:
    return WalmartTransaction(
        transactionId=f"TXN-{uuid.uuid4().hex[:8].upper()}",
        customerId=customer_id,
        storeId=store_id,
        cashierId=f"CASH-{uuid.uuid4().hex[:4].upper()}",
        transactionType=txn_type,
        amount=amount,
        paymentMethod=method,
        timestamp=_ts(days_ago=days_ago),
        receiptNumber=f"RCP-{uuid.uuid4().hex[:8].upper()}",
    )

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 1: STRUCTURING — cash deposits just below $10K
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_STRUCTURING = {
    "description": "Customer makes repeated $9,200–$9,800 cash purchases to avoid CTR",
    "alert": WalmartAlert(
        alertId="ALT-STRUCT-001",
        customerId="CUST-STRUCT-001",
        scenarioId="SCN-STRUCTURING-01",
        scenarioType=ScenarioType.STRUCTURING,
        alertScore=92.5,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-STRUCT-001", 9500.00, days_ago=1, store_id="WMT-101"),
            _txn("CUST-STRUCT-001", 9200.00, days_ago=3, store_id="WMT-101"),
            _txn("CUST-STRUCT-001", 9800.00, days_ago=6, store_id="WMT-101"),
            _txn("CUST-STRUCT-001", 9400.00, days_ago=8, store_id="WMT-101"),
            _txn("CUST-STRUCT-001", 9600.00, days_ago=12, store_id="WMT-101"),
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-STRUCT-001",
        partyId="PARTY-STRUCT-001",
        riskRating=RiskRating.HIGH,
        riskScore=91.0,
        totalSpend12Months=87500.0,
        cashPurchases12Months=78000.0,
        giftCardPurchases12Months=0.0,
        totalReturns12Months=200.0,
        storesVisited=["WMT-101"],
        paymentMethods=["CASH"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-STRUCT-001",
        firstName="James",
        lastName="Fontaine",
        dob="1975-03-22",
        ssn="XXX-XX-7823",
        phone="+1-555-0101",
        email="jfontaine@email.com",
        occupation="Contractor",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 2: THRESHOLD_AVOIDANCE — consistent $9,800 wire / money orders
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_THRESHOLD_AVOIDANCE = {
    "description": "Bi-weekly $9,800 money orders in cash — textbook threshold avoidance",
    "alert": WalmartAlert(
        alertId="ALT-THRESH-001",
        customerId="CUST-THRESH-001",
        scenarioId="SCN-THRESHOLD-01",
        scenarioType=ScenarioType.THRESHOLD_AVOIDANCE,
        alertScore=88.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-THRESH-001", 9800.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=2),
            _txn("CUST-THRESH-001", 9800.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=16),
            _txn("CUST-THRESH-001", 9800.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=30),
            _txn("CUST-THRESH-001", 9800.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=44),
            _txn("CUST-THRESH-001", 9800.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=58),
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-THRESH-001",
        partyId="PARTY-THRESH-001",
        riskRating=RiskRating.HIGH,
        riskScore=87.5,
        totalSpend12Months=49000.0,
        cashPurchases12Months=49000.0,
        giftCardPurchases12Months=0.0,
        totalReturns12Months=0.0,
        storesVisited=["WMT-210"],
        paymentMethods=["CASH"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-THRESH-001",
        firstName="Maria",
        lastName="Delgado",
        dob="1982-07-14",
        ssn="XXX-XX-4412",
        phone="+1-555-0202",
        email="mdelgado@mail.com",
        occupation="Self-Employed",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 3: STORE_HOPPING — same-day cash across 9 different stores
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_STORE_HOPPING = {
    "description": "Customer visits 9 Walmart stores in one day making $1,500–$2,000 cash purchases each",
    "alert": WalmartAlert(
        alertId="ALT-HOP-001",
        customerId="CUST-HOP-001",
        scenarioId="SCN-STOREHOP-01",
        scenarioType=ScenarioType.STORE_HOPPING,
        alertScore=95.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-HOP-001", 1800.00, store_id=f"WMT-{100+i}")
            for i in range(9)
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-HOP-001",
        partyId="PARTY-HOP-001",
        riskRating=RiskRating.CRITICAL,
        riskScore=95.0,
        totalSpend12Months=62000.0,
        cashPurchases12Months=58000.0,
        giftCardPurchases12Months=2000.0,
        totalReturns12Months=400.0,
        storesVisited=[f"WMT-{100+i}" for i in range(12)],
        paymentMethods=["CASH"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-HOP-001",
        firstName="Robert",
        lastName="Nguyen",
        dob="1990-11-30",
        ssn="XXX-XX-6678",
        phone="+1-555-0303",
        email="rnguyen@email.com",
        occupation="Unknown",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 4: SMURFING — network of linked individuals
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_SMURFING = {
    "description": "Coordinated smurfing: 6 linked individuals each buying $4,000–$5,000 money orders",
    "alert": WalmartAlert(
        alertId="ALT-SMURF-001",
        customerId="CUST-SMURF-001",
        scenarioId="SCN-SMURFING-01",
        scenarioType=ScenarioType.SMURFING,
        alertScore=97.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-SMURF-001", 4800.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=1, store_id="WMT-301"),
            _txn("CUST-SMURF-001", 4900.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=1, store_id="WMT-302"),
            _txn("CUST-SMURF-001", 4700.00, PaymentMethod.CASH, TransactionType.MONEY_ORDER, days_ago=2, store_id="WMT-303"),
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-SMURF-001",
        partyId="PARTY-SMURF-001",
        riskRating=RiskRating.CRITICAL,
        riskScore=97.0,
        totalSpend12Months=110000.0,
        cashPurchases12Months=105000.0,
        giftCardPurchases12Months=0.0,
        totalReturns12Months=0.0,
        storesVisited=["WMT-301", "WMT-302", "WMT-303", "WMT-304"],
        paymentMethods=["CASH"],
        linkedParties=["PARTY-SMURF-002", "PARTY-SMURF-003", "PARTY-SMURF-004",
                       "PARTY-SMURF-005", "PARTY-SMURF-006"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-SMURF-001",
        firstName="Carlos",
        lastName="Vega",
        dob="1968-05-19",
        ssn="XXX-XX-1199",
        phone="+1-555-0404",
        email="cvega@email.com",
        occupation="Import/Export",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 5: HIGH_RETURN_ACTIVITY — return fraud for gift cards
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_HIGH_RETURN = {
    "description": "Customer makes $45K in returns without receipts, receiving gift cards",
    "alert": WalmartAlert(
        alertId="ALT-RETURN-001",
        customerId="CUST-RETURN-001",
        scenarioId="SCN-HIGHRETURN-01",
        scenarioType=ScenarioType.HIGH_RETURN_ACTIVITY,
        alertScore=84.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-RETURN-001", 3200.00, PaymentMethod.GIFT_CARD, TransactionType.RETURN, days_ago=i*5, store_id="WMT-401")
            for i in range(10)
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-RETURN-001",
        partyId="PARTY-RETURN-001",
        riskRating=RiskRating.HIGH,
        riskScore=84.0,
        totalSpend12Months=8000.0,
        cashPurchases12Months=1000.0,
        giftCardPurchases12Months=32000.0,
        totalReturns12Months=45000.0,
        storesVisited=["WMT-401", "WMT-402"],
        paymentMethods=["CASH", "GIFT_CARD"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-RETURN-001",
        firstName="Linda",
        lastName="Cho",
        dob="1985-08-22",
        ssn="XXX-XX-8834",
        phone="+1-555-0505",
        email="lcho@email.com",
        occupation="Retail Worker",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 6: GIFT_CARD_ABUSE — bulk cash gift card purchases
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_GIFT_CARD_ABUSE = {
    "description": "Customer buys $2,000 in gift cards with cash 3x per week",
    "alert": WalmartAlert(
        alertId="ALT-GIFTCARD-001",
        customerId="CUST-GC-001",
        scenarioId="SCN-GIFTCARD-01",
        scenarioType=ScenarioType.GIFT_CARD_ABUSE,
        alertScore=86.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-GC-001", 2000.00, PaymentMethod.CASH, TransactionType.GIFT_CARD_PURCHASE, days_ago=i*2, store_id="WMT-501")
            for i in range(15)
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-GC-001",
        partyId="PARTY-GC-001",
        riskRating=RiskRating.HIGH,
        riskScore=86.0,
        totalSpend12Months=30000.0,
        cashPurchases12Months=30000.0,
        giftCardPurchases12Months=30000.0,
        totalReturns12Months=100.0,
        storesVisited=["WMT-501", "WMT-502"],
        paymentMethods=["CASH"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-GC-001",
        firstName="Wei",
        lastName="Zhang",
        dob="1979-02-14",
        ssn="XXX-XX-2345",
        phone="+1-555-0606",
        email="wzhang@email.com",
        occupation="Restaurant Owner",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 7: REPEATED_MERCHANDISE_PURCHASES — high-value electronics, resale
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_REPEATED_MERCH = {
    "description": "Same customer buys max-quantity high-value electronics for cash resale/laundering",
    "alert": WalmartAlert(
        alertId="ALT-MERCH-001",
        customerId="CUST-MERCH-001",
        scenarioId="SCN-MERCH-01",
        scenarioType=ScenarioType.REPEATED_MERCHANDISE_PURCHASES,
        alertScore=79.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-MERCH-001", 1200.00, PaymentMethod.CASH, TransactionType.PURCHASE, days_ago=i*4, store_id="WMT-601")
            for i in range(12)
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-MERCH-001",
        partyId="PARTY-MERCH-001",
        riskRating=RiskRating.HIGH,
        riskScore=79.0,
        totalSpend12Months=18000.0,
        cashPurchases12Months=18000.0,
        giftCardPurchases12Months=0.0,
        totalReturns12Months=0.0,
        storesVisited=["WMT-601", "WMT-602", "WMT-603"],
        paymentMethods=["CASH"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-MERCH-001",
        firstName="Ahmed",
        lastName="Hassan",
        dob="1972-12-05",
        ssn="XXX-XX-9911",
        phone="+1-555-0707",
        email="ahassan@email.com",
        occupation="Electronics Reseller",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Scenario 8: HIGH_CASH_ACTIVITY — massive unexplained cash volume
# ─────────────────────────────────────────────────────────────────────────────

SCENARIO_HIGH_CASH = {
    "description": "Individual with no apparent income source spending $8K+ cash weekly",
    "alert": WalmartAlert(
        alertId="ALT-HIGHCASH-001",
        customerId="CUST-CASH-001",
        scenarioId="SCN-HIGHCASH-01",
        scenarioType=ScenarioType.HIGH_CASH_ACTIVITY,
        alertScore=90.0,
        status="OPEN",
        createdDate=_ts(),
        transactions=[
            _txn("CUST-CASH-001", 8500.00, PaymentMethod.CASH, days_ago=i*7, store_id="WMT-701")
            for i in range(8)
        ],
    ),
    "customer": WalmartCustomer360(
        customerId="CUST-CASH-001",
        partyId="PARTY-CASH-001",
        riskRating=RiskRating.CRITICAL,
        riskScore=90.0,
        totalSpend12Months=68000.0,
        cashPurchases12Months=68000.0,
        giftCardPurchases12Months=0.0,
        totalReturns12Months=500.0,
        storesVisited=["WMT-701", "WMT-702"],
        paymentMethods=["CASH"],
    ),
    "person": WalmartPerson(
        partyId="PARTY-CASH-001",
        firstName="Dmitri",
        lastName="Volkov",
        dob="1965-09-17",
        ssn="XXX-XX-5566",
        phone="+1-555-0808",
        email="dvolkov@email.com",
        occupation="Unemployed",
    ),
}

# ─────────────────────────────────────────────────────────────────────────────
# Registry
# ─────────────────────────────────────────────────────────────────────────────

ALL_SCENARIOS: dict[str, dict] = {
    "structuring": SCENARIO_STRUCTURING,
    "threshold_avoidance": SCENARIO_THRESHOLD_AVOIDANCE,
    "store_hopping": SCENARIO_STORE_HOPPING,
    "smurfing": SCENARIO_SMURFING,
    "high_return_activity": SCENARIO_HIGH_RETURN,
    "gift_card_abuse": SCENARIO_GIFT_CARD_ABUSE,
    "repeated_merchandise": SCENARIO_REPEATED_MERCH,
    "high_cash_activity": SCENARIO_HIGH_CASH,
}

def get_scenario(name: str) -> dict:
    if name not in ALL_SCENARIOS:
        raise ValueError(f"Unknown scenario '{name}'. Available: {list(ALL_SCENARIOS.keys())}")
    return ALL_SCENARIOS[name]
