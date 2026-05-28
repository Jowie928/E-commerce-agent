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
    """一次库存决策需要的只读业务快照。

    这样 detector、planner、explainer 都不用知道数据库里有多少张表，
    它们只处理这个已经整理好的上下文对象。
    """

    products: list[Product]  # 商品基础信息：SKU、名称、日均销量、是否重点商品。
    inventory_snapshots: list[InventorySnapshot]  # 当前库存快照：平台仓库存、在途库存。
    reorder_policy: ReorderPolicy  # 补货策略：高风险阈值、安全库存天数、备货时间。
    suppliers: list[Supplier]  # 供应商信息：默认交期、可靠性等。
    supplier_products: list[SupplierProduct]  # 供应商和 SKU 的关系：供应商库存、成本、起订量。
    transit_rules: list[TransitRule]  # 仓库之间的运输规则：从哪到哪、需要几天。


class DataGateway:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def load_inventory_context(self) -> InventoryContext:
        """读取一次 Agent 决策所需的库存、商品、供应商、补货策略和运输规则。"""
        with get_session(self.db_path) as session:
            # 这里一次性读出 detector/planner/explainer 需要的所有表。
            # 这样业务组件不用在各自内部散落 SQL 查询。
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
