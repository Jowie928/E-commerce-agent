from dataclasses import dataclass
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import (
    InventorySnapshot,
    Product,
    ReorderPolicy,
    Supplier,
    SupplierProduct,
    TransitRule,
)


@dataclass(frozen=True)
class InventoryContext:
    products: list[Product]
    inventory_snapshots: list[InventorySnapshot]
    reorder_policy: ReorderPolicy
    suppliers: list[Supplier]
    supplier_products: list[SupplierProduct]
    transit_rules: list[TransitRule]


class DataGateway:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def load_inventory_context(self) -> InventoryContext:
        with get_session(self.db_path) as session:
            products = session.exec(select(Product)).all()
            snapshots = session.exec(select(InventorySnapshot)).all()
            policy = session.exec(select(ReorderPolicy)).first()
            suppliers = session.exec(select(Supplier)).all()
            supplier_products = session.exec(select(SupplierProduct)).all()
            transit_rules = session.exec(select(TransitRule)).all()

        if policy is None:
            policy = ReorderPolicy()

        return InventoryContext(
            products=products,
            inventory_snapshots=snapshots,
            reorder_policy=policy,
            suppliers=suppliers,
            supplier_products=supplier_products,
            transit_rules=transit_rules,
        )
