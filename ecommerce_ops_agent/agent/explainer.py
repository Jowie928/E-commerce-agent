from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import InventoryExplanation
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector, estimate_lead_time
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy


class InventoryExplainer:
    def explain(
        self,
        context: InventoryContext,
        sku: str,
        sku_memory_note: str | None = None,
        pending_task_id: str | None = None,
        pending_task_status: str | None = None,
    ) -> InventoryExplanation:
        """生成某个 SKU 的可读解释。

        解释器不会重新发明判断逻辑，而是复用 tick 同一套 detector、planner、guardrail。
        这样“表格里的风险”和“explain 输出的解释”来自同一份证据，不会互相矛盾。
        """
        product = next((item for item in context.products if item.sku == sku), None)
        if product is None:
            raise ValueError(f"未找到 SKU {sku}")

        # product 是商品基础信息；snapshot 是当前库存信息。
        # explain 需要把这两部分拼起来，才能解释“为什么会断货”。
        snapshot = next((item for item in context.inventory_snapshots if item.sku == sku), None)
        on_hand = snapshot.on_hand if snapshot is not None else 0
        in_transit = snapshot.in_transit if snapshot is not None else 0
        available = on_hand + in_transit

        # 这三个字段是解释的核心：
        # 1. days_until_stockout: 还能卖几天。
        # 2. lead_time_days: 补货需要几天。
        # 3. risk_gap_days: 两者差值，表示供应缺口。
        lead_time_days = estimate_lead_time(context)
        days_until_stockout = None
        risk_gap_days = None
        if product.daily_sales > 0:
            days_until_stockout = round(available / product.daily_sales, 1)
            risk_gap_days = round(lead_time_days - days_until_stockout, 1)

        # 复用检测器和计划器，不单独写一套解释专用判断逻辑。
        # 这样 explain 和 tick 看到的风险等级、建议动作是一致的。
        alerts = InventoryRiskDetector().detect(context)
        alert = next((item for item in alerts if item.target_ref == sku), None)
        actions = RuleBasedPlanner().plan([alert] if alert else [], context)
        action = actions[0] if actions else None
        action_params = action.params if action is not None else {}

        # 解释里也展示审批状态。
        # 用户不仅要知道“建议补货”，还要知道“为什么不能自动执行，必须人工批准”。
        requires_approval = False
        if action is not None:
            decision = GuardrailPolicy().check(action)
            requires_approval = decision.requires_approval

        # severity_label 是给用户看的中文风险描述。
        severity_label = "高风险" if alert and alert.severity == "high" else "风险"
        if alert is None:
            severity_label = "暂无高风险"

        if days_until_stockout is None:
            stockout_text = "无法根据日均销量估算断货时间"
            gap_text = "无法计算供应缺口"
        else:
            stockout_text = f"预计 {days_until_stockout:.1f} 天后断货"
            gap_text = f"供应缺口约 {risk_gap_days:.1f} 天"

        action_text = "当前没有生成补货 action。"
        if pending_task_id is not None:
            action_text = (
                f"已有待处理补货任务 {pending_task_id}，"
                "当前不重复生成新的补货 action。"
            )
        elif action is not None and requires_approval:
            suggested_quantity = action_params.get("suggested_quantity")
            supplier_code = action_params.get("supplier_code")
            supplier_name = action_params.get("supplier_name")
            if suggested_quantity is not None and supplier_code:
                supplier_limited_text = ""
                if action_params.get("supplier_limited"):
                    supplier_limited_text = (
                        f"供应商当前库存不足，仍有 "
                        f"{action_params.get('unfilled_quantity', 0)} 件缺口，"
                        "审批时需要人工确认替代方案。"
                    )
                action_text = (
                    f"建议向 {supplier_code}（{supplier_name}）"
                    f"补货 {suggested_quantity} 件，创建补货任务 {action.action_id}，"
                    f"执行前需要人工审批。{supplier_limited_text}"
                )
            else:
                action_text = f"建议创建补货任务 {action.action_id}，执行前需要人工审批。"
        memory_notes = [sku_memory_note] if sku_memory_note else []
        memory_text = f"业务记忆：{sku_memory_note}。" if sku_memory_note else ""
        # 当前版本不接 LLM（大语言模型），所以解释文本由确定性字段拼出来。
        # 未来即使换成大模型润色，也应该继续引用这些字段，避免空泛解释。
        explanation_text = (
            f"{sku} 是{severity_label}库存项。"
            f"当前可用库存 {available}，日均销量 {product.daily_sales:g}，"
            f"{stockout_text}，补货预计需要 {lead_time_days} 天，{gap_text}。"
            f"{memory_text}"
            f"{action_text}"
        )

        return InventoryExplanation(
            # 返回结构化字段，而不只返回一段字符串。
            # 测试和未来 LLM 润色都可以依赖这些字段。
            sku=sku,
            severity=alert.severity if alert else None,
            on_hand=on_hand,
            in_transit=in_transit,
            available_stock=available,
            daily_sales=product.daily_sales,
            days_until_stockout=days_until_stockout,
            lead_time_days=lead_time_days,
            risk_gap_days=risk_gap_days,
            recommended_action_id=None if pending_task_id else (action.action_id if action else None),
            suggested_quantity=action_params.get("suggested_quantity"),
            target_stock=action_params.get("target_stock"),
            raw_restock_quantity=action_params.get("raw_restock_quantity"),
            rounded_restock_quantity=action_params.get("rounded_restock_quantity"),
            supplier_code=action_params.get("supplier_code"),
            supplier_name=action_params.get("supplier_name"),
            supplier_stock=action_params.get("supplier_stock"),
            min_order_quantity=action_params.get("min_order_quantity"),
            supplier_limited=bool(action_params.get("supplier_limited", False)),
            unfilled_quantity=int(action_params.get("unfilled_quantity", 0)),
            pending_task_id=pending_task_id,
            pending_task_status=pending_task_status,
            requires_approval=False if pending_task_id else requires_approval,
            evidence=action.evidence if action else (alert.evidence if alert else []),
            memory_notes=memory_notes,
            explanation=explanation_text,
        )
