from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import ActionProposal, Alert
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy
from ecommerce_ops_agent.observability.trace import TraceLogger
from ecommerce_ops_agent.tools.registry import ToolRegistry, ToolResult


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


def approve_action(db_path: Path, trace_path: Path, action_id: str) -> ToolResult:
    trace = TraceLogger(trace_path)
    tick_result = run_tick(db_path=db_path, trace_path=trace_path)
    action = next((item for item in tick_result.actions if item.action_id == action_id), None)
    if action is None:
        return ToolResult(success=False, message=f"未找到 action {action_id}")

    result = ToolRegistry(db_path).execute(action)
    trace.write(
        "action_approved",
        {
            "action_id": action_id,
            "success": result.success,
            "message": result.message,
        },
    )
    return result
