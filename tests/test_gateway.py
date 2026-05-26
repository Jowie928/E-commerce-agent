from pathlib import Path

from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.gateway.data_gateway import DataGateway


def test_gateway_loads_inventory_context(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    seed_demo_data(db_path)

    gateway = DataGateway(db_path)
    context = gateway.load_inventory_context()

    assert len(context.products) >= 3
    assert len(context.inventory_snapshots) >= 3
    assert context.reorder_policy.safety_stock_days == 7
