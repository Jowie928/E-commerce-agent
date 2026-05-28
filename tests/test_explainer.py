from pathlib import Path

from ecommerce_ops_agent.app import explain_sku
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_explain_sku_returns_structured_inventory_evidence(tmp_path: Path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    explanation = explain_sku(db_path=db_path, trace_path=trace_path, sku="SKU-A")

    assert explanation.sku == "SKU-A"
    assert explanation.severity == "high"
    assert explanation.on_hand == 20
    assert explanation.in_transit == 0
    assert explanation.available_stock == 20
    assert explanation.daily_sales == 10
    assert explanation.days_until_stockout == 2.0
    assert explanation.lead_time_days == 16
    assert explanation.risk_gap_days == 14.0
    assert explanation.recommended_action_id == "ACT-RESTOCK-SKU-A"
    assert explanation.suggested_quantity == 200
    assert explanation.target_stock == 230
    assert explanation.supplier_code == "SUP-1"
    assert explanation.supplier_name == "Demo Supplier One"
    assert explanation.supplier_limited is True
    assert explanation.unfilled_quantity == 10
    assert explanation.requires_approval is True
    assert "当前可用库存 20" in explanation.explanation
    assert "建议向 SUP-1" in explanation.explanation
    assert "补货 200 件" in explanation.explanation
    assert trace_path.exists()
