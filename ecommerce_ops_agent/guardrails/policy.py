from pydantic import BaseModel

from ecommerce_ops_agent.agent.schemas import ActionProposal


class GuardrailDecision(BaseModel):
    allowed: bool
    requires_approval: bool
    reason: str


class GuardrailPolicy:
    """动作安全策略。

    它是 Planner 和 ToolRegistry 之间的安全闸门：
    Planner 可以提出建议，但只有白名单动作能通过；高风险动作必须人工审批。
    """

    allowed_actions = {"create_restock_task"}  # 当前唯一允许执行的动作：创建补货任务。
    always_approval_actions = {"create_restock_task"}  # 即使允许，也必须人工审批。

    def check(self, action: ActionProposal) -> GuardrailDecision:
        """检查动作是否允许，以及是否需要用户 approve。"""
        if action.action_type not in self.allowed_actions:
            # 不认识的动作直接拦截。
            # 例如未来模型生成 `issue_refund`，当前版本不会执行退款。
            return GuardrailDecision(
                allowed=False,
                requires_approval=True,
                reason=f"动作 {action.action_type} 不在工具白名单中。",
            )

        # 需要审批的条件：
        # 1. 这个动作类型本来就要求审批；
        # 2. 风险等级是 medium/high；
        # 3. action 自己声明 requires_approval=True。
        requires_approval = (
            action.action_type in self.always_approval_actions
            or action.risk_level in {"medium", "high"}
            or action.requires_approval
        )

        return GuardrailDecision(
            allowed=True,
            requires_approval=requires_approval,
            reason="动作在白名单中，执行前需要人工确认。" if requires_approval else "动作允许自动执行。",
        )
