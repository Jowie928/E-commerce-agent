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
    sku_a_action = next(action for action in result.actions if action.target_ref == "SKU-A")
    assert sku_a_action.params["suggested_quantity"] == 200
    assert sku_a_action.params["target_stock"] == 230
    assert sku_a_action.params["supplier_code"] == "SUP-1"
    assert sku_a_action.params["supplier_limited"] is True
    assert sku_a_action.params["unfilled_quantity"] == 10
    assert trace_path.exists()
