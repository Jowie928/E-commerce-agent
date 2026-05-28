from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import Alert, EvidenceRef
from ecommerce_ops_agent.data.models import (
    InventorySnapshot,
    Product,
    ReorderPolicy,
    Supplier,
    SupplierProduct,
    TransitRule,
)
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext


def test_planner_generates_restock_action_for_stockout_alert():
    alert = Alert(
        alert_id="ALERT-STOCK-SKU-A",
        alert_type="inventory_stockout_risk",
        severity="high",
        target_ref="SKU-A",
        title="SKU-A 存在断货风险",
        reason="预计 2 天后断货，补货预计需要 9 天。",
        evidence=[EvidenceRef(source_ref="inventory:SKU-A", summary="库存不足")],
    )

    actions = RuleBasedPlanner().plan([alert])

    assert len(actions) == 1
    assert actions[0].action_type == "create_restock_task"
    assert actions[0].requires_approval is True


def test_planner_calculates_supplier_limited_restock_quantity_from_context():
    alert = _stockout_alert("SKU-A", "high")
    context = _inventory_context(
        product=Product(sku="SKU-A", name="Priority Coffee Grinder", daily_sales=10, is_priority=True),
        snapshot=InventorySnapshot(sku="SKU-A", node_id="NODE-PLATFORM", on_hand=20, in_transit=0),
        supplier_product=SupplierProduct(
            supplier_code="SUP-1",
            sku="SKU-A",
            supplier_stock=200,
            cost_price=25,
            min_order_quantity=50,
        ),
    )

    actions = RuleBasedPlanner().plan([alert], context)

    assert len(actions) == 1
    params = actions[0].params
    assert params["target_stock"] == 230
    assert params["available_stock"] == 20
    assert params["raw_restock_quantity"] == 210
    assert params["rounded_restock_quantity"] == 250
    assert params["suggested_quantity"] == 200
    assert params["supplier_code"] == "SUP-1"
    assert params["supplier_name"] == "Demo Supplier One"
    assert params["supplier_stock"] == 200
    assert params["min_order_quantity"] == 50
    assert params["supplier_limited"] is True
    assert params["unfilled_quantity"] == 10
    assert "SUP-1" in actions[0].reason
    assert any(item.source_ref == "supplier:SUP-1:SKU-A" for item in actions[0].evidence)


def test_planner_rounds_restock_quantity_up_to_supplier_moq():
    alert = _stockout_alert("SKU-M", "medium")
    context = _inventory_context(
        product=Product(sku="SKU-M", name="MOQ Example", daily_sales=1, is_priority=False),
        snapshot=InventorySnapshot(sku="SKU-M", node_id="NODE-PLATFORM", on_hand=4, in_transit=0),
        supplier_product=SupplierProduct(
            supplier_code="SUP-1",
            sku="SKU-M",
            supplier_stock=100,
            cost_price=8,
            min_order_quantity=10,
        ),
    )

    actions = RuleBasedPlanner().plan([alert], context)

    assert len(actions) == 1
    params = actions[0].params
    assert params["target_stock"] == 23
    assert params["available_stock"] == 4
    assert params["raw_restock_quantity"] == 19
    assert params["rounded_restock_quantity"] == 20
    assert params["suggested_quantity"] == 20
    assert params["supplier_limited"] is False
    assert params["unfilled_quantity"] == 0


def _stockout_alert(sku: str, severity: str) -> Alert:
    return Alert(
        alert_id=f"ALERT-STOCK-{sku}",
        alert_type="inventory_stockout_risk",
        severity=severity,
        target_ref=sku,
        title=f"{sku} 存在断货风险",
        reason="预计很快断货，补货周期更长。",
        evidence=[EvidenceRef(source_ref=f"inventory:{sku}", summary="库存不足")],
    )


def _inventory_context(
    product: Product,
    snapshot: InventorySnapshot,
    supplier_product: SupplierProduct,
) -> InventoryContext:
    return InventoryContext(
        products=[product],
        inventory_snapshots=[snapshot],
        reorder_policy=ReorderPolicy(safety_stock_days=7, prep_days=2),
        suppliers=[
            Supplier(
                supplier_code="SUP-1",
                name="Demo Supplier One",
                default_lead_time_days=7,
                reliability_score=0.75,
            )
        ],
        supplier_products=[supplier_product],
        transit_rules=[
            TransitRule(
                from_node_id="NODE-INTERNAL",
                to_node_id="NODE-PLATFORM",
                transit_type="standard",
                standard_days=7,
            )
        ],
    )
