from pathlib import Path

from ecommerce_ops_agent.app import run_tick
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_run_tick_returns_alerts_and_actions(tmp_path: Path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    result = run_tick(db_path=db_path, trace_path=trace_path)

    assert result.summary.scanned_skus == 3
    assert result.summary.alerts >= 1
    assert result.summary.actions >= 1
    assert result.summary.high_risk_alerts >= 1
    assert len(result.alerts) >= 1
    assert len(result.actions) >= 1
    assert trace_path.exists()
