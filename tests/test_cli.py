from typer.testing import CliRunner

from ecommerce_ops_agent.cli import app
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_cli_version_command():
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "E-commerce Ops Agent" in result.stdout


def test_cli_explain_command_prints_inventory_evidence(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "explain",
            "SKU-A",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "SKU-A 是高风险库存项" in result.stdout
    assert "当前可用库存: 20" in result.stdout
    assert "预计断货时间: 2.0 天" in result.stdout
