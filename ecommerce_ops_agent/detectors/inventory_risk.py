from ecommerce_ops_agent.agent.schemas import Alert, EvidenceRef
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext


class InventoryRiskDetector:
    def detect(self, context: InventoryContext) -> list[Alert]:
        snapshots_by_sku = {item.sku: item for item in context.inventory_snapshots}
        alerts: list[Alert] = []

        for product in context.products:
            snapshot = snapshots_by_sku.get(product.sku)
            if snapshot is None or product.daily_sales <= 0:
                continue

            available = snapshot.on_hand + snapshot.in_transit
            days_until_stockout = available / product.daily_sales
            lead_time_days = self._estimate_lead_time(context)
            risk_gap = lead_time_days - days_until_stockout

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

    def _estimate_lead_time(self, context: InventoryContext) -> int:
        transit_days = max((rule.standard_days for rule in context.transit_rules), default=0)
        supplier_days = max((supplier.default_lead_time_days for supplier in context.suppliers), default=0)
        return supplier_days + transit_days + context.reorder_policy.prep_days
