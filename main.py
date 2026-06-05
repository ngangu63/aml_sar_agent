"""
main.py — Application entrypoints

Usage:
    # Start FastAPI server
    uv run python main.py serve

    # Run agent on a test scenario
    uv run python main.py run --scenario structuring

    # Run agent on custom alert JSON file
    uv run python main.py run --alert-file my_alert.json

    # List available scenarios
    uv run python main.py scenarios
"""
from __future__ import annotations

import asyncio
import json
import os
import sys

# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def cmd_serve():
    """Start the FastAPI server."""
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    print(f"\n🚀 Starting AML SAR Agent API on http://0.0.0.0:{port}")
    print("   Swagger UI:  http://localhost:8000/docs")
    print("   ReDoc:       http://localhost:8000/redoc\n")
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=port,
        reload=os.getenv("APP_ENV", "development") == "development",
        log_level="info",
    )


async def cmd_run_scenario(scenario_name: str):
    """Run agent on a built-in test scenario."""
    from rich.console import Console
    from rich.panel import Panel
    from rich import box

    console = Console()

    from data.sample_cases import ALL_SCENARIOS, get_scenario
    from agents.aml_agent import run_aml_agent

    if scenario_name not in ALL_SCENARIOS:
        console.print(f"[red]Unknown scenario '{scenario_name}'[/red]")
        console.print(f"Available: {', '.join(ALL_SCENARIOS.keys())}")
        sys.exit(1)

    sc = get_scenario(scenario_name)
    console.print(Panel(
        f"[bold]Scenario:[/bold] {scenario_name}\n"
        f"[bold]Description:[/bold] {sc['description']}\n"
        f"[bold]Alert ID:[/bold] {sc['alert'].alertId}\n"
        f"[bold]Customer:[/bold] {sc['alert'].customerId}\n"
        f"[bold]Alert Score:[/bold] {sc['alert'].alertScore}",
        title="🔍 AML Agent — Processing Alert",
        border_style="cyan",
        box=box.DOUBLE,
    ))

    result = await run_aml_agent(sc["alert"])

    console.print("\n[bold green]✅ Agent Complete[/bold green]")
    console.print(f"  Session ID:      {result.session_id}")
    console.print(f"  Risk Level:      {result.risk_assessment.get('risk_level', 'N/A')}")
    console.print(f"  Risk Score:      {result.risk_assessment.get('composite_risk_score', 'N/A')}")
    console.print(f"  Decision:        {result.risk_assessment.get('final_decision', 'N/A')}")
    console.print(f"  Approval:        {result.approval_decision.value}")
    if result.draft_sar:
        console.print(f"  SAR ID:          {result.draft_sar.sarId}")
        console.print(f"  SAR Status:      {result.draft_sar.status.value}")
    if result.submission_result:
        console.print(f"  BSA Tracking ID: {result.submission_result.get('bsa_tracking_id', 'N/A')}")
    if result.errors:
        console.print(f"  [red]Errors: {result.errors}[/red]")


def cmd_list_scenarios():
    """Print available test scenarios."""
    from rich.table import Table
    from rich.console import Console
    from data.sample_cases import ALL_SCENARIOS

    console = Console()
    table = Table(title="Available AML Test Scenarios", show_header=True)
    table.add_column("Key", style="cyan")
    table.add_column("Scenario Type", style="yellow")
    table.add_column("Score")
    table.add_column("Description")

    for key, sc in ALL_SCENARIOS.items():
        table.add_row(
            key,
            sc["alert"].scenarioType.value,
            str(sc["alert"].alertScore),
            sc["description"][:60] + "...",
        )
    console.print(table)


def main():
    args = sys.argv[1:]

    if not args or args[0] == "serve":
        cmd_serve()

    elif args[0] == "scenarios":
        cmd_list_scenarios()

    elif args[0] == "run":
        if "--scenario" in args:
            idx = args.index("--scenario")
            scenario = args[idx + 1]
            asyncio.run(cmd_run_scenario(scenario))
        elif "--alert-file" in args:
            idx = args.index("--alert-file")
            fpath = args[idx + 1]
            from config import WalmartAlert
            from agents.aml_agent import run_aml_agent
            with open(fpath) as f:
                alert = WalmartAlert(**json.load(f))
            asyncio.run(run_aml_agent(alert))
        else:
            print("Usage: python main.py run --scenario <name>")
            print("       python main.py run --alert-file <path>")
            sys.exit(1)

    else:
        print("Commands: serve | run | scenarios")
        sys.exit(1)


if __name__ == "__main__":
    main()
