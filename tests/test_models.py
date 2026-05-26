from ecommerce_ops_agent.data.models import InventorySnapshot, Product


def test_product_has_generic_sku_fields():
    product = Product(sku="SKU-A", name="Demo Product", daily_sales=10)
    assert product.sku == "SKU-A"
    assert product.daily_sales == 10


def test_inventory_snapshot_tracks_on_hand_and_in_transit():
    snapshot = InventorySnapshot(
        sku="SKU-A",
        node_id="NODE-PLATFORM",
        on_hand=20,
        in_transit=30,
    )
    assert snapshot.on_hand == 20
    assert snapshot.in_transit == 30
