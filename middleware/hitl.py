"""
middleware/hitl.py
──────────────────
Human-in-the-Loop (HITL) middleware.

Responsibilities:
  1. Render a rich approval prompt to stdout (console / CLI mode)
  2. Expose an async event for the FastAPI layer to POST a decision
  3. Block agent execution until decision arrives or timeout

In production this would integrate with a Slack bot, email workflow,
or a compliance portal. Here we support:
  - AUTO mode  (HITL_AUTO_APPROVE=true)   – for CI testing
  - CONSOLE mode (interactive terminal)
  - API mode  (decision posted via FastAPI /approvals/{id})
"""
from __future__ import annotations

import asyncio
import json
import os
from datetime import datetime
from typing import Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt, Confirm
from rich import box

from config import (
    ApprovalDecision,
    ApprovalRequest,
    ApprovalResponse,
    FinCENSAR,
    settings,
)

console = Console()

# Global in-memory store for pending approvals (keyed by approval_id)
# In production: Redis / DB-backed
_pending_approvals: dict[str, ApprovalRequest] = {}
_approval_events: dict[str, asyncio.Event] = {}
_approval_responses: dict[str, ApprovalResponse] = {}


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def create_approval_request(
    session_id: str,
    sar: FinCENSAR,
    risk_summary: dict,
    agent_recommendation: str,
) -> ApprovalRequest:
    """Register a new HITL approval request and return it."""
    req = ApprovalRequest(
        session_id=session_id,
        sar=sar,
        risk_summary=risk_summary,
        agent_recommendation=agent_recommendation,
        timeout_seconds=settings.hitl_timeout,
    )
    _pending_approvals[req.approval_id] = req
    _approval_events[req.approval_id] = asyncio.Event()
    return req


async def wait_for_approval(approval_id: str) -> ApprovalResponse:
    """
    Block until:
      - A human posts a decision via the API, OR
      - AUTO_APPROVE is enabled, OR
      - The timeout is reached (auto-reject on timeout)
    """
    req = _pending_approvals.get(approval_id)
    if not req:
        raise ValueError(f"Unknown approval_id: {approval_id}")

    # ── AUTO mode (CI / testing) ──────────────────────────────────────────
    if settings.hitl_auto_approve:
        console.print(
            "[yellow]⚡ HITL AUTO-APPROVE enabled — approving automatically[/yellow]"
        )
        resp = ApprovalResponse(
            approval_id=approval_id,
            session_id=req.session_id,
            decision=ApprovalDecision.APPROVED,
            approver_id="AUTO-SYSTEM",
            comments="Auto-approved by system (HITL_AUTO_APPROVE=true)",
        )
        _deliver_response(approval_id, resp)
        return resp

    # ── CONSOLE mode (interactive) ────────────────────────────────────────
    if os.isatty(0):
        return await _console_approval(approval_id, req)

    # ── API mode – wait for event ─────────────────────────────────────────
    console.print(
        f"\n[bold cyan]⏳ Waiting {req.timeout_seconds}s for human approval "
        f"(approval_id={approval_id})…[/bold cyan]\n"
        "POST to [bold]/approvals/{approval_id}[/bold] with your decision.\n"
    )
    _print_sar_summary(req)

    try:
        await asyncio.wait_for(
            _approval_events[approval_id].wait(),
            timeout=req.timeout_seconds,
        )
        return _approval_responses[approval_id]
    except asyncio.TimeoutError:
        console.print("[red]⏰ Approval timed out — auto-rejecting SAR[/red]")
        resp = ApprovalResponse(
            approval_id=approval_id,
            session_id=req.session_id,
            decision=ApprovalDecision.REJECTED,
            approver_id="SYSTEM-TIMEOUT",
            comments="Auto-rejected: no response within timeout window",
        )
        _deliver_response(approval_id, resp)
        return resp


def post_approval_decision(approval_id: str, response: ApprovalResponse) -> bool:
    """Called by FastAPI endpoint to deliver a human decision."""
    if approval_id not in _pending_approvals:
        return False
    _deliver_response(approval_id, response)
    return True


def get_pending_approvals() -> list[dict]:
    """List all pending approvals (for the API dashboard)."""
    result = []
    for aid, req in _pending_approvals.items():
        if aid not in _approval_responses:
            result.append({
                "approval_id": aid,
                "session_id": req.session_id,
                "sar_id": req.sar.sarId,
                "agent_recommendation": req.agent_recommendation,
                "requested_at": req.requested_at,
                "timeout_seconds": req.timeout_seconds,
                "risk_score": req.risk_summary.get("composite_risk_score", "N/A"),
                "customer_id": req.risk_summary.get("customer_id", "N/A"),
            })
    return result


def get_approval_request(approval_id: str) -> Optional[ApprovalRequest]:
    return _pending_approvals.get(approval_id)


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────

def _deliver_response(approval_id: str, resp: ApprovalResponse) -> None:
    _approval_responses[approval_id] = resp
    if approval_id in _approval_events:
        _approval_events[approval_id].set()


def _print_sar_summary(req: ApprovalRequest) -> None:
    sar = req.sar
    risk = req.risk_summary

    # ── Header panel ──────────────────────────────────────────────────────
    console.print(
        Panel.fit(
            f"[bold red]⚠  SUSPICIOUS ACTIVITY REPORT — HUMAN APPROVAL REQUIRED[/bold red]\n"
            f"[dim]Approval ID:[/dim] {req.approval_id}\n"
            f"[dim]Session ID:[/dim]  {req.session_id}\n"
            f"[dim]SAR ID:[/dim]      {sar.sarId}\n"
            f"[dim]Requested:[/dim]   {req.requested_at}",
            box=box.DOUBLE,
            border_style="red",
            title="[bold]HITL Review Gate[/bold]",
        )
    )

    # ── Risk summary table ────────────────────────────────────────────────
    risk_table = Table(title="Risk Summary", box=box.SIMPLE_HEAVY, show_header=True)
    risk_table.add_column("Metric", style="cyan", no_wrap=True)
    risk_table.add_column("Value", style="bold white")
    for k, v in risk.items():
        risk_table.add_row(str(k), str(v))
    console.print(risk_table)

    # ── Subjects ──────────────────────────────────────────────────────────
    sub_table = Table(title="SAR Subjects", box=box.SIMPLE_HEAVY)
    sub_table.add_column("Subject ID")
    sub_table.add_column("Name")
    sub_table.add_column("Risk Rating", style="red")
    for s in sar.subjects:
        name = f"{s.firstName or ''} {s.lastName or ''}".strip() or s.businessName or "N/A"
        sub_table.add_row(s.subjectId, name, str(s.riskRating or "N/A"))
    console.print(sub_table)

    # ── Suspicious activity ───────────────────────────────────────────────
    sa = sar.suspiciousActivity
    console.print(
        Panel(
            f"[bold]Categories:[/bold] {', '.join(c.value for c in sa.activityCategories)}\n"
            f"[bold]Period:[/bold]     {sa.activityStartDate} → {sa.activityEndDate}\n"
            f"[bold]Total Amount:[/bold] ${sa.totalAmount:,.2f}" if sa.totalAmount else "",
            title="Suspicious Activity",
            border_style="yellow",
        )
    )

    # ── Narrative excerpt ─────────────────────────────────────────────────
    narrative_excerpt = sar.narrative.summary[:500] + "…" if len(sar.narrative.summary) > 500 else sar.narrative.summary
    console.print(
        Panel(narrative_excerpt, title="Narrative (excerpt)", border_style="blue")
    )

    # ── Agent recommendation ──────────────────────────────────────────────
    console.print(
        Panel(
            f"[bold green]{req.agent_recommendation}[/bold green]",
            title="AI Agent Recommendation",
            border_style="green",
        )
    )


async def _console_approval(approval_id: str, req: ApprovalRequest) -> ApprovalResponse:
    """Interactive terminal approval flow."""
    _print_sar_summary(req)

    console.print("\n[bold]Full SAR JSON:[/bold]")
    console.print_json(req.sar.model_dump_json(indent=2))

    decision_str = Prompt.ask(
        "\n[bold cyan]Decision[/bold cyan]",
        choices=["APPROVE", "REJECT"],
        default="REJECT",
    )
    comments = Prompt.ask("[cyan]Comments (optional)[/cyan]", default="")
    approver_id = Prompt.ask("[cyan]Your approver ID / name[/cyan]", default="compliance-officer")

    decision = ApprovalDecision.APPROVED if decision_str == "APPROVE" else ApprovalDecision.REJECTED
    resp = ApprovalResponse(
        approval_id=approval_id,
        session_id=req.session_id,
        decision=decision,
        approver_id=approver_id,
        comments=comments,
    )
    _deliver_response(approval_id, resp)
    return resp
