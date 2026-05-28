from math import ceil

from ecommerce_ops_agent.agent.schemas import ActionProposal, Alert, EvidenceRef
from ecommerce_ops_agent.detectors.inventory_risk import estimate_lead_time
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext


class RuleBasedPlanner:
    def plan(
        self,
        alerts: list[Alert],
        context: InventoryContext | None = None,
    ) -> list[ActionProposal]:
        """把告警转换成动作建议。

        Planner 不执行动作，只生成 ActionProposal。
        真正写数据库必须等用户 approve 后，由 ToolRegistry 调用工具完成。

        context 是库存上下文。传入 context 时，Planner 会按真实业务字段计算补货量；
        不传 context 时，保留第一版固定数量逻辑，避免旧调用直接失效。
        """
        actions: list[ActionProposal] = []
        for alert in alerts:
            # 当前 planner 只处理库存断货告警。
            # 未来如果加入订单/退款告警，会在这里增加新的 action_type。
            if alert.alert_type != "inventory_stockout_risk":
                continue

            if context is None:
                actions.append(self._legacy_restock_action(alert))
                continue

            actions.append(self._context_aware_restock_action(alert, context))
        return actions

    def _legacy_restock_action(self, alert: Alert) -> ActionProposal:
        # 第一版逻辑：没有上下文时只能按风险等级给固定数量。
        suggested_quantity = 120 if alert.severity == "high" else 60
        return ActionProposal(
            action_id=f"ACT-RESTOCK-{alert.target_ref}",
            action_type="create_restock_task",
            risk_level=alert.severity,
            target_ref=alert.target_ref,
            params={
                "sku": alert.target_ref,
                "suggested_quantity": suggested_quantity,
            },
            reason=f"根据告警 {alert.alert_id}，建议创建补货任务。",
            evidence=alert.evidence,
            requires_approval=True,
        )

    def _context_aware_restock_action(
        self,
        alert: Alert,
        context: InventoryContext,
    ) -> ActionProposal:
        # 新版逻辑：补货量来自“目标库存 - 当前可用库存”，再结合 MOQ 和供应商库存。
        product = next((item for item in context.products if item.sku == alert.target_ref), None)
        snapshot = next(
            (item for item in context.inventory_snapshots if item.sku == alert.target_ref),
            None,
        )
        if product is None or product.daily_sales <= 0:
            return self._legacy_restock_action(alert)

        available_stock = 0
        if snapshot is not None:
            available_stock = snapshot.on_hand + snapshot.in_transit

        lead_time_days = estimate_lead_time(context)
        safety_stock_days = context.reorder_policy.safety_stock_days
        target_coverage_days = lead_time_days + safety_stock_days
        target_stock = ceil(product.daily_sales * target_coverage_days)
        raw_restock_quantity = max(target_stock - available_stock, 0)

        supplier_plan = self._choose_supplier_plan(
            context=context,
            sku=alert.target_ref,
            raw_restock_quantity=raw_restock_quantity,
        )
        if supplier_plan is None:
            rounded_restock_quantity = raw_restock_quantity
            suggested_quantity = raw_restock_quantity
            params = {
                "sku": alert.target_ref,
                "suggested_quantity": suggested_quantity,
                "target_stock": target_stock,
                "available_stock": available_stock,
                "raw_restock_quantity": raw_restock_quantity,
                "rounded_restock_quantity": rounded_restock_quantity,
                "lead_time_days": lead_time_days,
                "safety_stock_days": safety_stock_days,
                "target_coverage_days": target_coverage_days,
                "supplier_code": None,
                "supplier_name": None,
                "supplier_stock": None,
                "min_order_quantity": None,
                "supplier_limited": False,
                "unfilled_quantity": 0,
                "moq_satisfied": True,
            }
            reason = (
                f"根据告警 {alert.alert_id}，目标库存 {target_stock}，"
                f"当前可用库存 {available_stock}，建议补货 {suggested_quantity} 件；"
                "当前没有匹配供应商资料，需要人工确认供应来源。"
            )
            evidence = alert.evidence
        else:
            params = {
                "sku": alert.target_ref,
                "suggested_quantity": supplier_plan["suggested_quantity"],
                "target_stock": target_stock,
                "available_stock": available_stock,
                "raw_restock_quantity": raw_restock_quantity,
                "rounded_restock_quantity": supplier_plan["rounded_restock_quantity"],
                "lead_time_days": lead_time_days,
                "safety_stock_days": safety_stock_days,
                "target_coverage_days": target_coverage_days,
                "supplier_code": supplier_plan["supplier_code"],
                "supplier_name": supplier_plan["supplier_name"],
                "supplier_stock": supplier_plan["supplier_stock"],
                "supplier_lead_time_days": supplier_plan["supplier_lead_time_days"],
                "supplier_reliability_score": supplier_plan["supplier_reliability_score"],
                "min_order_quantity": supplier_plan["min_order_quantity"],
                "supplier_limited": supplier_plan["supplier_limited"],
                "unfilled_quantity": supplier_plan["unfilled_quantity"],
                "moq_satisfied": supplier_plan["moq_satisfied"],
            }
            reason = self._build_supplier_reason(alert, params)
            evidence = [
                *alert.evidence,
                EvidenceRef(
                    source_ref=f"supplier:{params['supplier_code']}:{alert.target_ref}",
                    summary=(
                        f"供应商 {params['supplier_code']}（{params['supplier_name']}）"
                        f"可供 {params['supplier_stock']} 件，"
                        f"MOQ {params['min_order_quantity']}，"
                        f"可靠性 {params['supplier_reliability_score']}"
                    ),
                ),
            ]

        return ActionProposal(
            action_id=f"ACT-RESTOCK-{alert.target_ref}",
            action_type="create_restock_task",
            risk_level=alert.severity,
            target_ref=alert.target_ref,
            params=params,
            reason=reason,
            evidence=evidence,
            requires_approval=True,
        )

    def _choose_supplier_plan(
        self,
        context: InventoryContext,
        sku: str,
        raw_restock_quantity: int,
    ) -> dict | None:
        suppliers_by_code = {item.supplier_code: item for item in context.suppliers}
        candidates = []
        for supplier_product in context.supplier_products:
            if supplier_product.sku != sku:
                continue
            supplier = suppliers_by_code.get(supplier_product.supplier_code)
            if supplier is None:
                continue

            min_order_quantity = max(supplier_product.min_order_quantity, 1)
            rounded_restock_quantity = self._round_up_to_moq(
                raw_restock_quantity,
                min_order_quantity,
            )
            supplier_stock = max(supplier_product.supplier_stock, 0)
            suggested_quantity = min(rounded_restock_quantity, supplier_stock)
            unfilled_quantity = max(raw_restock_quantity - suggested_quantity, 0)
            supplier_limited = suggested_quantity < raw_restock_quantity
            moq_satisfied = suggested_quantity == 0 or suggested_quantity >= min_order_quantity
            candidates.append(
                {
                    "supplier_code": supplier.supplier_code,
                    "supplier_name": supplier.name,
                    "supplier_stock": supplier_stock,
                    "supplier_lead_time_days": supplier.default_lead_time_days,
                    "supplier_reliability_score": supplier.reliability_score,
                    "min_order_quantity": min_order_quantity,
                    "rounded_restock_quantity": rounded_restock_quantity,
                    "suggested_quantity": suggested_quantity,
                    "supplier_limited": supplier_limited,
                    "unfilled_quantity": unfilled_quantity,
                    "moq_satisfied": moq_satisfied,
                }
            )

        if not candidates:
            return None

        # 排序含义：
        # 1. 优先选不缺货的供应商；
        # 2. 如果都缺货，选能供最多货的供应商；
        # 3. 再看可靠性；
        # 4. 交期越短越靠前。
        return sorted(
            candidates,
            key=lambda item: (
                not item["supplier_limited"],
                item["suggested_quantity"],
                item["supplier_reliability_score"],
                -item["supplier_lead_time_days"],
            ),
            reverse=True,
        )[0]

    def _round_up_to_moq(self, quantity: int, min_order_quantity: int) -> int:
        if quantity <= 0:
            return 0
        return ceil(quantity / min_order_quantity) * min_order_quantity

    def _build_supplier_reason(self, alert: Alert, params: dict) -> str:
        base = (
            f"根据告警 {alert.alert_id}，目标库存 {params['target_stock']}，"
            f"当前可用库存 {params['available_stock']}，"
            f"原始补货缺口 {params['raw_restock_quantity']} 件。"
            f"选择供应商 {params['supplier_code']}（{params['supplier_name']}），"
            f"MOQ {params['min_order_quantity']}，建议补货 {params['suggested_quantity']} 件。"
        )
        if params["supplier_limited"]:
            return (
                f"{base}供应商当前可供 {params['supplier_stock']} 件，"
                f"低于 MOQ 取整后的 {params['rounded_restock_quantity']} 件，"
                f"仍有 {params['unfilled_quantity']} 件缺口，需要人工审批时确认。"
            )
        if params["rounded_restock_quantity"] != params["raw_restock_quantity"]:
            return (
                f"{base}由于 MOQ 限制，补货量从 "
                f"{params['raw_restock_quantity']} 件上调到 "
                f"{params['rounded_restock_quantity']} 件。"
            )
        return base
