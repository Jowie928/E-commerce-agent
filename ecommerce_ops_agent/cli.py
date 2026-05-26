from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ecommerce_ops_agent.app import approve_action, explain_sku, run_tick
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
    console.print(
        f"Scanned {result.summary.scanned_skus} SKU(s), "
        f"found {result.summary.alerts} alert(s), "
        f"{result.summary.high_risk_alerts} high risk, "
        f"generated {result.summary.actions} action proposal(s)."
    )
    table = Table(title="Inventory Risk Alerts")
    table.add_column("Alert")
    table.add_column("Severity")
    table.add_column("SKU")
    table.add_column("Reason")
    for alert in result.alerts:
        table.add_row(alert.alert_id, alert.severity, alert.target_ref, alert.reason)
    console.print(table)
    console.print(f"Generated {len(result.actions)} action proposal(s).")

    if result.actions:
        action_table = Table(title="Action Proposals")
        action_table.add_column("Action")
        action_table.add_column("Type")
        action_table.add_column("SKU")
        action_table.add_column("Approval")
        for action in result.actions:
            action_table.add_row(
                action.action_id,
                action.action_type,
                action.target_ref,
                "required" if action.requires_approval else "not required",
            )
        console.print(action_table)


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
def explain(
    sku: str,
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    try:
        explanation = explain_sku(db_path=db_path, trace_path=trace_path, sku=sku)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    severity = "高风险" if explanation.severity == "high" else "风险"
    console.print(f"{explanation.sku} 是{severity}库存项。")
    console.print(f"当前可用库存: {explanation.available_stock}")
    console.print(f"平台仓库存: {explanation.on_hand}")
    console.print(f"在途库存: {explanation.in_transit}")
    console.print(f"日均销量: {explanation.daily_sales:g}")
    if explanation.days_until_stockout is not None:
        console.print(f"预计断货时间: {explanation.days_until_stockout:.1f} 天")
    console.print(f"补货预计需要: {explanation.lead_time_days} 天")
    if explanation.risk_gap_days is not None:
        console.print(f"供应缺口: {explanation.risk_gap_days:.1f} 天")
    if explanation.recommended_action_id:
        console.print(f"建议动作: {explanation.recommended_action_id}")
        console.print(f"需要审批: {'是' if explanation.requires_approval else '否'}")
    console.print(explanation.explanation)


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
