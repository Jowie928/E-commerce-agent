from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import (
    InventoryNode,
    InventorySnapshot,
    Organization,
    Product,
    ReorderPolicy,
    Store,
    Supplier,
    SupplierProduct,
    TransitRule,
)


def seed_demo_data(db_path: Path) -> None:
    init_db(db_path)
    with get_session(db_path) as session:
        if session.exec(select(Product)).first():
            return

        session.add(Organization(id=1, name="Demo Commerce Co"))
        session.add(Store(id=1, organization_id=1, platform="marketplace", name="Demo Marketplace Store"))

        session.add(Product(sku="SKU-A", name="Priority Coffee Grinder", daily_sales=10, is_priority=True, gross_margin=0.42))
        session.add(Product(sku="SKU-B", name="Standard Water Bottle", daily_sales=2, is_priority=False, gross_margin=0.18))
        session.add(Product(sku="SKU-C", name="New Kitchen Scale", daily_sales=5, is_priority=True, gross_margin=0.35))

        session.add(InventoryNode(node_id="NODE-INTERNAL", name="Internal Warehouse", node_type="inner", platform="internal"))
        session.add(InventoryNode(node_id="NODE-PLATFORM", name="Platform Warehouse", node_type="outer", platform="marketplace"))

        session.add(InventorySnapshot(sku="SKU-A", node_id="NODE-PLATFORM", on_hand=20, in_transit=0))
        session.add(InventorySnapshot(sku="SKU-B", node_id="NODE-PLATFORM", on_hand=120, in_transit=0))
        session.add(InventorySnapshot(sku="SKU-C", node_id="NODE-PLATFORM", on_hand=18, in_transit=20))

        session.add(ReorderPolicy(organization_id=1, safety_stock_days=7, reorder_cycle_days=30, prep_days=2))
        session.add(TransitRule(from_node_id="NODE-INTERNAL", to_node_id="NODE-PLATFORM", transit_type="standard", standard_days=7))

        session.add(Supplier(supplier_code="SUP-1", name="Demo Supplier One", default_lead_time_days=7, reliability_score=0.75))
        session.add(SupplierProduct(supplier_code="SUP-1", sku="SKU-A", supplier_stock=200, cost_price=25, min_order_quantity=50))
        session.add(SupplierProduct(supplier_code="SUP-1", sku="SKU-B", supplier_stock=1000, cost_price=5, min_order_quantity=100))
        session.add(SupplierProduct(supplier_code="SUP-1", sku="SKU-C", supplier_stock=40, cost_price=12, min_order_quantity=50))

        session.commit()
