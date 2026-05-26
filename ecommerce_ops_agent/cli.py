import typer

app = typer.Typer(help="E-commerce Ops Agent CLI")


@app.callback()
def main() -> None:
    pass


@app.command()
def version() -> None:
    typer.echo("E-commerce Ops Agent v0.1.0")


if __name__ == "__main__":
    app()
