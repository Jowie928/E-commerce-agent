from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ecommerce_ops_agent.app import run_tick
from ecommerce_ops_agent.data.seed import seed_demo_data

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


if __name__ == "__main__":
    app()
