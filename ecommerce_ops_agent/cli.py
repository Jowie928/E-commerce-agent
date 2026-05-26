from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ecommerce_ops_agent.app import approve_action, run_tick
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.evals.runner import run_evals
from ecommerce_ops_agent.observability.metrics import summarize_trace

app = typer.Typer(help="E-commerce Ops Agent CLI")
console = Console()


@app.callback()
def main() -> None:
    pass


@app.command()
def version() -> None:
    typer.echo("E-commerce Ops Agent v0.1.0")


@app.command()
def seed(db_path: Path = Path("data/ecommerce_agent.db")) -> None:
    seed_demo_data(db_path)
    typer.echo(f"Seeded demo data into {db_path}")


@app.command()
def tick(
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    result = run_tick(db_path=db_path, trace_path=trace_path)
    table = Table(title="Inventory Risk Alerts")
    table.add_column("Alert")
    table.add_column("Severity")
    table.add_column("SKU")
    table.add_column("Reason")
    for alert in result.alerts:
        table.add_row(alert.alert_id, alert.severity, alert.target_ref, alert.reason)
    console.print(table)
    console.print(f"Generated {len(result.actions)} action proposal(s).")


@app.command()
def approve(
    action_id: str,
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    result = approve_action(db_path=db_path, trace_path=trace_path, action_id=action_id)
    console.print(result.message)


@app.command()
def reject(action_id: str) -> None:
    console.print(f"Rejected action {action_id}")


@app.command()
def eval(work_dir: Path = Path(".eval-runs")) -> None:
    result = run_evals(work_dir)
    console.print(f"Eval: {result.passed}/{result.total} passed, {result.failed} failed")


@app.command("trace-summary")
def trace_summary(trace_path: Path = Path(".traces/latest.jsonl")) -> None:
    summary = summarize_trace(trace_path)
    console.print(summary)


if __name__ == "__main__":
    app()
