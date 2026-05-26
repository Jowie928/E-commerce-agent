from typer.testing import CliRunner

from ecommerce_ops_agent.cli import app


def test_cli_version_command():
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "E-commerce Ops Agent" in result.stdout
