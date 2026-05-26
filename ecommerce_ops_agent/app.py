from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import ActionProposal, Alert
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy
from ecommerce_ops_agent.observability.trace import TraceLogger


class TickResult(BaseModel):
    alerts: list[Alert]
    actions: list[ActionProposal]


def run_tick(db_path: Path, trace_path: Path) -> TickResult:
    trace = TraceLogger(trace_path)
    trace.write("tick_started", {"db_path": str(db_path)})

    context = DataGateway(db_path).load_inventory_context()
    alerts = InventoryRiskDetector().detect(context)
    actions = RuleBasedPlanner().plan(alerts)

    guardrail = GuardrailPolicy()
    guarded_actions = []
    for action in actions:
        decision = guardrail.check(action)
        trace.write(
            "guardrail_checked",
            {
                "action_id": action.action_id,
                "allowed": decision.allowed,
                "requires_approval": decision.requires_approval,
                "reason": decision.reason,
            },
        )
        if decision.allowed:
            action.requires_approval = decision.requires_approval
            guarded_actions.append(action)

    trace.write("tick_finished", {"alerts": len(alerts), "actions": len(guarded_actions)})
    return TickResult(alerts=alerts, actions=guarded_actions)
