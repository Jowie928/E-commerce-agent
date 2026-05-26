from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy


def test_high_risk_restock_requires_approval():
    action = ActionProposal(
        action_id="ACT-RESTOCK-SKU-A",
        action_type="create_restock_task",
        risk_level="high",
        target_ref="SKU-A",
        params={"sku": "SKU-A", "suggested_quantity": 120},
        reason="补货风险高",
        requires_approval=False,
    )

    decision = GuardrailPolicy().check(action)

    assert decision.allowed is True
    assert decision.requires_approval is True


def test_unregistered_action_is_blocked():
    action = ActionProposal(
        action_id="ACT-REFUND-1",
        action_type="issue_refund",
        risk_level="high",
        target_ref="ORDER-1",
        params={},
        reason="退款",
    )

    decision = GuardrailPolicy().check(action)

    assert decision.allowed is False
