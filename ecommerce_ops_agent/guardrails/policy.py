from pydantic import BaseModel

from ecommerce_ops_agent.agent.schemas import ActionProposal


class GuardrailDecision(BaseModel):
    allowed: bool
    requires_approval: bool
    reason: str


class GuardrailPolicy:
    allowed_actions = {"create_restock_task"}
    always_approval_actions = {"create_restock_task"}

    def check(self, action: ActionProposal) -> GuardrailDecision:
        if action.action_type not in self.allowed_actions:
            return GuardrailDecision(
                allowed=False,
                requires_approval=True,
                reason=f"动作 {action.action_type} 不在工具白名单中。",
            )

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
