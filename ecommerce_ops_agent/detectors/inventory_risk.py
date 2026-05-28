from ecommerce_ops_agent.agent.schemas import Alert, EvidenceRef
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext


def estimate_lead_time(context: InventoryContext) -> int:
    """估算完整补货周期：供应商交期 + 运输时间 + 内部备货时间。"""
    # transit_days: 从内部仓到平台仓的运输时间。
    transit_days = max((rule.standard_days for rule in context.transit_rules), default=0)
    # supplier_days: 从供应商拿到货的时间。
    supplier_days = max((supplier.default_lead_time_days for supplier in context.suppliers), default=0)
    # prep_days: 内部备货/处理时间，来自补货策略。
    return supplier_days + transit_days + context.reorder_policy.prep_days


class InventoryRiskDetector:
    def detect(self, context: InventoryContext) -> list[Alert]:
        """把库存上下文转换成断货风险告警。

        Detector 只回答“有没有风险、风险多高、证据是什么”，
        不负责生成补货任务，也不负责执行任何动作。
        """
        snapshots_by_sku = {item.sku: item for item in context.inventory_snapshots}
        alerts: list[Alert] = []

        for product in context.products:
            # product 是商品主数据，包含 SKU 和日均销量。
            # snapshot 是该 SKU 当前库存状态，包含现货和在途。
            snapshot = snapshots_by_sku.get(product.sku)
            if snapshot is None or product.daily_sales <= 0:
                continue

            # available: 当前可用于覆盖销售的总库存。
            # days_until_stockout: 按日均销量估算还能卖几天。
            # risk_gap: 补货周期 - 可售天数；大于 0 表示货还没补到就会先断货。
            available = snapshot.on_hand + snapshot.in_transit
            days_until_stockout = available / product.daily_sales
            lead_time_days = estimate_lead_time(context)
            risk_gap = lead_time_days - days_until_stockout

            # 判断风险的核心逻辑：
            # 1. 如果预计断货天数低于高风险阈值，说明马上要断货。
            # 2. 如果补货周期大于预计断货天数，说明货还没补到就会先卖完。
            if days_until_stockout <= context.reorder_policy.high_risk_days or risk_gap > 0:
                severity = "high" if product.is_priority or risk_gap >= 3 else "medium"
                alerts.append(
                    Alert(
                        alert_id=f"ALERT-STOCK-{product.sku}",
                        alert_type="inventory_stockout_risk",
                        severity=severity,
                        target_ref=product.sku,
                        title=f"{product.sku} 存在断货风险",
                        reason=(
                            f"预计 {days_until_stockout:.1f} 天后断货，"
                            f"补货预计需要 {lead_time_days} 天。"
                        ),
                        evidence=[
                            EvidenceRef(
                                source_ref=f"inventory:{product.sku}",
                                summary=f"当前可用库存 {available}，日均销量 {product.daily_sales}",
                            ),
                            EvidenceRef(
                                source_ref=f"policy:reorder:{context.reorder_policy.organization_id}",
                                summary=f"高风险阈值 {context.reorder_policy.high_risk_days} 天",
                            ),
                        ],
                    )
                )

        return alerts
