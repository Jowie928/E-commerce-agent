from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import InventoryExplanation
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector, estimate_lead_time
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy


class InventoryExplainer:
    def explain(self, context: InventoryContext, sku: str) -> InventoryExplanation:
        product = next((item for item in context.products if item.sku == sku), None)
        if product is None:
            raise ValueError(f"未找到 SKU {sku}")

        snapshot = next((item for item in context.inventory_snapshots if item.sku == sku), None)
        on_hand = snapshot.on_hand if snapshot is not None else 0
        in_transit = snapshot.in_transit if snapshot is not None else 0
        available = on_hand + in_transit

        lead_time_days = estimate_lead_time(context)
        days_until_stockout = None
        risk_gap_days = None
        if product.daily_sales > 0:
            days_until_stockout = round(available / product.daily_sales, 1)
            risk_gap_days = round(lead_time_days - days_until_stockout, 1)

        alerts = InventoryRiskDetector().detect(context)
        alert = next((item for item in alerts if item.target_ref == sku), None)
        actions = RuleBasedPlanner().plan([alert] if alert else [])
        action = actions[0] if actions else None

        requires_approval = False
        if action is not None:
            decision = GuardrailPolicy().check(action)
            requires_approval = decision.requires_approval

        severity_label = "高风险" if alert and alert.severity == "high" else "风险"
        if alert is None:
            severity_label = "暂无高风险"

        if days_until_stockout is None:
            stockout_text = "无法根据日均销量估算断货时间"
            gap_text = "无法计算供应缺口"
        else:
            stockout_text = f"预计 {days_until_stockout:.1f} 天后断货"
            gap_text = f"供应缺口约 {risk_gap_days:.1f} 天"

        action_text = (
            f"建议创建补货任务 {action.action_id}，执行前需要人工审批。"
            if action is not None and requires_approval
            else "当前没有生成补货 action。"
        )
        explanation_text = (
            f"{sku} 是{severity_label}库存项。"
            f"当前可用库存 {available}，日均销量 {product.daily_sales:g}，"
            f"{stockout_text}，补货预计需要 {lead_time_days} 天，{gap_text}。"
            f"{action_text}"
        )

        return InventoryExplanation(
            sku=sku,
            severity=alert.severity if alert else None,
            on_hand=on_hand,
            in_transit=in_transit,
            available_stock=available,
            daily_sales=product.daily_sales,
            days_until_stockout=days_until_stockout,
            lead_time_days=lead_time_days,
            risk_gap_days=risk_gap_days,
            recommended_action_id=action.action_id if action else None,
            requires_approval=requires_approval,
            evidence=alert.evidence if alert else [],
            explanation=explanation_text,
        )
