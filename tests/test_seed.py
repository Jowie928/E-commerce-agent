from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import Product, SupplierProduct
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_seed_demo_data_creates_products_and_supplier_stock(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    seed_demo_data(db_path)

    with get_session(db_path) as session:
        products = session.exec(select(Product)).all()
        supplier_products = session.exec(select(SupplierProduct)).all()

    assert len(products) >= 3
    assert any(product.sku == "SKU-A" for product in products)
    assert any(item.sku == "SKU-A" for item in supplier_products)
