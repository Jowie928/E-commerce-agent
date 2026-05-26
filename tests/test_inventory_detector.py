from pathlib import Path

from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway


def test_inventory_detector_flags_priority_stockout_risk(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    seed_demo_data(db_path)

    context = DataGateway(db_path).load_inventory_context()
    alerts = InventoryRiskDetector().detect(context)

    sku_a_alerts = [alert for alert in alerts if alert.target_ref == "SKU-A"]
    assert sku_a_alerts
    assert sku_a_alerts[0].severity == "high"
    assert "预计" in sku_a_alerts[0].reason
