# 🏦 Walmart AML SAR Filing AI Agent

Production-grade **Anti-Money Laundering** agent that analyses Walmart retail transaction alerts, investigates them via **7 MCP servers**, generates FinCEN-compliant SAR filings, enforces a **Human-in-the-Loop** approval gate, and submits to FinCEN — all orchestrated by **LangGraph**.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                     FastAPI Service (:8000)                          │
│  POST /analyze  ·  GET /sessions/:id  ·  POST /approvals/:id/decide │
└─────────────────────────┬───────────────────────────────────────────┘
                          │
                 ┌────────▼────────┐
                 │  LangGraph DAG  │  (LangChain 1.3.2 + GPT-5)
                 └────────┬────────┘
                          │
        ┌─────────────────▼──────────────────────┐
        │           Agent Nodes                   │
        │                                         │
        │  1. ingest_alert                        │
        │       ↓                                 │
        │  2. gather_intelligence ──► 7 MCP Tools │
        │       ↓                                 │
        │  3. assess_risk  (LLM)                  │
        │       ↓                                 │
        │  4. decide_sar  (LLM)                   │
        │       ↓                                 │
        │  5. build_sar   (LLM → FinCEN JSON)     │
        │       ↓                                 │
        │  6. ███ HITL GATE ███  ◄── Human        │
        │       ↓                                 │
        │  7. submit_sar  → FinCEN BSA E-Filing   │
        │       ↓                                 │
        │  8. close_case  → Case Mgmt + Audit     │
        └─────────────────────────────────────────┘

MCP Servers (7):
  MCP-1  TransactionIntelligenceMCP  – fetch & score transactions
  MCP-2  Customer360MCP              – full customer profile
  MCP-3  RiskScoringMCP             – ML composite risk score
  MCP-4  CaseManagementMCP          – open/update AML cases
  MCP-5  SanctionsScreeningMCP      – OFAC/EU/UN/INTERPOL
  MCP-6  WatchlistMCP               – internal lists + PEPs
  MCP-7  NetworkAnalysisMCP         – entity graph / ring detection
```

---

## Quick Start

### Prerequisites
- Python 3.11+
- [uv](https://docs.astral.sh/uv/) installed
- OpenAI API key (GPT-5 access)

### 1. Install

```bash
cd aml_sar_agent
cp .env.example .env
# Edit .env: set OPENAI_API_KEY

uv sync
```

### 2. Run FastAPI server

```bash
uv run python main.py serve
# → http://localhost:8000/docs
```

### 3. Run a test scenario from CLI

```bash
# List all scenarios
uv run python main.py scenarios

# Run structuring scenario (auto-approve in dev)
HITL_AUTO_APPROVE=true uv run python main.py run --scenario structuring
```

### 4. Run all tests

```bash
HITL_AUTO_APPROVE=true uv run pytest tests/ -v
```

---

## API Walkthrough

### Step 1 — Submit an alert

```bash
curl -X POST http://localhost:8000/analyze/scenario/structuring
# → {"session_id": "abc-123", "status": "STARTED", ...}
```

### Step 2 — Check pending HITL approvals

```bash
curl http://localhost:8000/approvals
# → {"pending_count": 1, "approvals": [...]}
```

### Step 3 — Human reviews and approves

```bash
curl -X POST http://localhost:8000/approvals/{approval_id}/decide \
  -H "Content-Type: application/json" \
  -d '{
    "decision": "APPROVED",
    "approver_id": "officer.smith@walmart.com",
    "comments": "Confirmed structuring pattern. SAR warranted."
  }'
```

### Step 4 — Check session result

```bash
curl http://localhost:8000/sessions/{session_id}
# → {sar_id, bsa_tracking_id, sar_status: "SUBMITTED", ...}
```

### Step 5 — Retrieve filed SAR JSON

```bash
curl http://localhost:8000/sar/{sar_id}
```

---

## Test Scenarios

| Key | Scenario | Alert Score | Description |
|-----|----------|-------------|-------------|
| `structuring` | STRUCTURING | 92.5 | $9,200–$9,800 cash below CTR threshold |
| `threshold_avoidance` | THRESHOLD_AVOIDANCE | 88.0 | Bi-weekly $9,800 money orders |
| `store_hopping` | STORE_HOPPING | 95.0 | Same-day cash across 9 stores |
| `smurfing` | SMURFING | 97.0 | 6 linked individuals coordinating |
| `high_return_activity` | HIGH_RETURN_ACTIVITY | 84.0 | $45K returns → gift cards |
| `gift_card_abuse` | GIFT_CARD_ABUSE | 86.0 | Bulk cash gift card buys 3x/week |
| `repeated_merchandise` | REPEATED_MERCH | 79.0 | High-value electronics for resale |
| `high_cash_activity` | HIGH_CASH_ACTIVITY | 90.0 | $8K+ unexplained cash weekly |

---

## HITL Configuration

| Mode | How to activate |
|------|----------------|
| **Auto-approve** (CI/test) | `HITL_AUTO_APPROVE=true` in .env |
| **Console** (interactive) | Run CLI in a TTY terminal |
| **API** (production) | POST to `/approvals/{id}/decide` from compliance portal |

Approval timeout (default 300s) is configurable via `HITL_TIMEOUT_SECONDS`.

---

## Schema Alignment

| Schema | Used for |
|--------|---------|
| `retailWalmartSchema.json` | Input data models: Customer360, Transaction, Alert, AMLProfile |
| `FinCEN_SAR.json` | Output: complete SAR structure submitted to FinCEN |

---

## Project Structure

```
aml_sar_agent/
├── main.py                    # CLI entrypoint
├── config.py                  # Settings + all Pydantic models
├── pyproject.toml             # uv dependencies (langchain==1.3.2)
├── .env.example               # Environment variable template
│
├── mcp_servers/
│   └── tools.py               # All 7 MCP StructuredTools
│
├── agents/
│   └── aml_agent.py           # LangGraph DAG (8 nodes)
│
├── middleware/
│   └── hitl.py                # Human-in-the-Loop gate
│
├── api/
│   └── main.py                # FastAPI service
│
├── data/
│   └── sample_cases.py        # 8 test scenarios
│
├── tests/
│   └── test_aml_agent.py      # Full test suite
│
└── sar_output/                # Filed SAR JSON files (auto-created)
```
