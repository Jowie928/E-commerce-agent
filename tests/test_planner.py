from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import Alert, EvidenceRef


def test_planner_generates_restock_action_for_stockout_alert():
    alert = Alert(
        alert_id="ALERT-STOCK-SKU-A",
        alert_type="inventory_stockout_risk",
        severity="high",
        target_ref="SKU-A",
        title="SKU-A 存在断货风险",
        reason="预计 2 天后断货，补货预计需要 9 天。",
        evidence=[EvidenceRef(source_ref="inventory:SKU-A", summary="库存不足")],
    )

    actions = RuleBasedPlanner().plan([alert])

    assert len(actions) == 1
    assert actions[0].action_type == "create_restock_task"
    assert actions[0].requires_approval is True
