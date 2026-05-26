from pathlib import Path

import typer

from ecommerce_ops_agent.data.seed import seed_demo_data

app = typer.Typer(help="E-commerce Ops Agent CLI")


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


if __name__ == "__main__":
    app()
