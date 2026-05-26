from ecommerce_ops_agent.agent.schemas import ActionProposal, Alert


class RuleBasedPlanner:
    def plan(self, alerts: list[Alert]) -> list[ActionProposal]:
        actions: list[ActionProposal] = []
        for alert in alerts:
            if alert.alert_type != "inventory_stockout_risk":
                continue
            suggested_quantity = 120 if alert.severity == "high" else 60
            actions.append(
                ActionProposal(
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
            )
        return actions
