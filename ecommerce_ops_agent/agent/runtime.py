import json
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlmodel import select

from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import AgentRunRecord, AgentRunStepRecord, OpsTask
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy
from ecommerce_ops_agent.observability.audit import record_audit_event
from ecommerce_ops_agent.observability.trace import TraceLogger
from ecommerce_ops_agent.tools.registry import ToolRegistry


class AgentRunStatus:
    CREATED = "created"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ALLOWED_STATUS_TRANSITIONS = {
    AgentRunStatus.CREATED: {AgentRunStatus.RUNNING},
    AgentRunStatus.RUNNING: {
        AgentRunStatus.WAITING_FOR_APPROVAL,
        AgentRunStatus.COMPLETED,
        AgentRunStatus.FAILED,
    },
    AgentRunStatus.WAITING_FOR_APPROVAL: {
        AgentRunStatus.APPROVED,
        AgentRunStatus.CANCELLED,
    },
    AgentRunStatus.APPROVED: {AgentRunStatus.EXECUTING},
    AgentRunStatus.EXECUTING: {
        AgentRunStatus.COMPLETED,
        AgentRunStatus.FAILED,
    },
}


class AgentRunStepView(BaseModel):
    step_name: str
    status: str
    summary: str = ""
    payload: dict = Field(default_factory=dict)


class AgentRunView(BaseModel):
    run_id: str
    goal: str
    status: str
    action_ids: list[str] = Field(default_factory=list)
    steps: list[AgentRunStepView] = Field(default_factory=list)
    approved_action_id: str | None = None
    tool_result_success: bool | None = None
    result: dict = Field(default_factory=dict)


class AgentRunEventView(BaseModel):
    event_type: str
    status: str
    summary: str = ""
    payload: dict = Field(default_factory=dict)


class AgentRuntime:
    """把业务组件串成一次可暂停、可恢复的 Agent 运行。"""

    def __init__(self, db_path: Path, trace_path: Path) -> None:
        self.db_path = db_path
        self.trace_path = trace_path
        self.trace = TraceLogger(trace_path)

    def start_run(self, goal: str) -> AgentRunView:
        run_id = f"RUN-{uuid4().hex[:12].upper()}"
        self._save_run(run_id=run_id, goal=goal, status=AgentRunStatus.CREATED, result={})
        self._transition_run(run_id=run_id, next_status=AgentRunStatus.RUNNING)
        self.trace.write("agent_run_started", {"run_id": run_id, "goal": goal})

        context = DataGateway(self.db_path).load_inventory_context()
        self._append_step(
            run_id=run_id,
            step_name="observe_inventory",
            status="completed",
            summary=f"读取 {len(context.products)} 个 SKU 的库存上下文。",
            payload={"scanned_skus": len(context.products)},
        )

        alerts = InventoryRiskDetector().detect(context)
        self._append_step(
            run_id=run_id,
            step_name="detect_risk",
            status="completed",
            summary=f"发现 {len(alerts)} 条库存风险告警。",
            payload={"alert_ids": [alert.alert_id for alert in alerts]},
        )

        actions = RuleBasedPlanner().plan(alerts, context)
        self._append_step(
            run_id=run_id,
            step_name="plan_action",
            status="completed",
            summary=f"生成 {len(actions)} 条动作建议。",
            payload={"action_ids": [action.action_id for action in actions]},
        )

        guarded_actions = self._guard_actions(actions)
        self._append_step(
            run_id=run_id,
            step_name="check_guardrail",
            status="completed",
            summary=f"{len(guarded_actions)} 条动作建议通过安全检查。",
            payload={"action_ids": [action.action_id for action in guarded_actions]},
        )

        result = {
            "actions": [action.model_dump() for action in guarded_actions],
            "action_ids": [action.action_id for action in guarded_actions],
        }
        if guarded_actions:
            self._append_step(
                run_id=run_id,
                step_name="wait_for_approval",
                status="waiting",
                summary="动作建议需要人工审批，运行暂停。",
                payload={"action_ids": result["action_ids"]},
            )
            self._transition_run(
                run_id=run_id,
                next_status=AgentRunStatus.WAITING_FOR_APPROVAL,
                result_updates=result,
            )
        else:
            self._append_step(
                run_id=run_id,
                step_name="record_result",
                status="completed",
                summary="没有需要审批的动作建议，运行结束。",
                payload={},
            )
            self._transition_run(
                run_id=run_id,
                next_status=AgentRunStatus.COMPLETED,
                result_updates=result,
            )

        self.trace.write(
            "agent_run_waiting" if guarded_actions else "agent_run_completed",
            {"run_id": run_id, "action_ids": result["action_ids"]},
        )
        return self.get_run(run_id)

    def approve_run(
        self,
        run_id: str,
        action_id: str,
        actor: str = "system",
        source: str = "runtime",
        request_id: str | None = None,
    ) -> AgentRunView:
        run = self._load_run_record(run_id)
        if run.status != AgentRunStatus.WAITING_FOR_APPROVAL:
            raise ValueError(f"运行 {run_id} 当前状态不是 waiting_for_approval")

        result = json.loads(run.result_json or "{}")
        action_data = next(
            (item for item in result.get("actions", []) if item["action_id"] == action_id),
            None,
        )
        if action_data is None:
            raise ValueError(f"运行 {run_id} 中未找到动作 {action_id}")

        action = ActionProposal.model_validate(action_data)
        self._transition_run(run_id=run_id, next_status=AgentRunStatus.APPROVED)
        self._transition_run(run_id=run_id, next_status=AgentRunStatus.EXECUTING)
        tool_result = ToolRegistry(self.db_path).execute(action)
        self._append_step(
            run_id=run_id,
            step_name="execute_tool",
            status="completed" if tool_result.success else "failed",
            summary=tool_result.message,
            payload={"action_id": action_id, "success": tool_result.success},
        )

        result["approved_action_id"] = action_id
        result["tool_result_success"] = tool_result.success
        result["tool_result_message"] = tool_result.message
        self._append_step(
            run_id=run_id,
            step_name="record_result",
            status="completed",
            summary="运行结果已记录。",
            payload={"approved_action_id": action_id},
        )
        self._transition_run(
            run_id=run_id,
            next_status=AgentRunStatus.COMPLETED if tool_result.success else AgentRunStatus.FAILED,
            result_updates=result,
        )
        self.trace.write(
            "agent_run_approved",
            {
                "run_id": run_id,
                "action_id": action_id,
                "success": tool_result.success,
            },
        )
        record_audit_event(
            self.db_path,
            actor=actor,
            source=source,
            action="approve_run",
            target_ref=action_id,
            run_id=run_id,
            request_id=request_id,
            detail={"success": tool_result.success, "message": tool_result.message},
        )
        return self.get_run(run_id)

    def get_run(self, run_id: str) -> AgentRunView:
        run = self._load_run_record(run_id)
        result = json.loads(run.result_json or "{}")
        with get_session(self.db_path) as session:
            steps = session.exec(
                select(AgentRunStepRecord)
                .where(AgentRunStepRecord.run_id == run_id)
                .order_by(AgentRunStepRecord.id)
            ).all()
        return AgentRunView(
            run_id=run.run_id,
            goal=run.goal,
            status=run.status,
            action_ids=result.get("action_ids", []),
            approved_action_id=result.get("approved_action_id"),
            tool_result_success=result.get("tool_result_success"),
            result=result,
            steps=[
                AgentRunStepView(
                    step_name=step.step_name,
                    status=step.status,
                    summary=step.summary,
                    payload=json.loads(step.payload_json or "{}"),
                )
                for step in steps
            ],
        )

    def get_latest_run(self, status: str | None = None) -> AgentRunView:
        run = self._load_latest_run_record(status=status)
        return self.get_run(run.run_id)

    def get_events(self, run_id: str) -> list[AgentRunEventView]:
        self._load_run_record(run_id)
        with get_session(self.db_path) as session:
            steps = session.exec(
                select(AgentRunStepRecord)
                .where(AgentRunStepRecord.run_id == run_id)
                .order_by(AgentRunStepRecord.id)
            ).all()
        return [
            AgentRunEventView(
                event_type=step.step_name,
                status=step.status,
                summary=step.summary,
                payload=json.loads(step.payload_json or "{}"),
            )
            for step in steps
        ]

    def _guard_actions(self, actions: list[ActionProposal]) -> list[ActionProposal]:
        pending_tasks_by_sku = self._load_pending_restock_tasks_by_sku()
        guardrail = GuardrailPolicy()
        guarded_actions = []
        for action in actions:
            if action.target_ref in pending_tasks_by_sku:
                continue
            decision = guardrail.check(action)
            if decision.allowed:
                action.requires_approval = decision.requires_approval
                guarded_actions.append(action)
        return guarded_actions

    def _load_pending_restock_tasks_by_sku(self) -> dict[str, OpsTask]:
        with get_session(self.db_path) as session:
            tasks = session.exec(
                select(OpsTask).where(
                    OpsTask.task_type == "restock",
                    OpsTask.status == "pending",
                )
            ).all()
        return {task.sku: task for task in tasks}

    def _save_run(self, run_id: str, goal: str, status: str, result: dict) -> None:
        result = {**result, "status_history": [status]}
        with get_session(self.db_path) as session:
            session.add(
                AgentRunRecord(
                    run_id=run_id,
                    goal=goal,
                    status=status,
                    result_json=json.dumps(result, ensure_ascii=False),
                )
            )
            session.commit()

    def _transition_run(
        self,
        run_id: str,
        next_status: str,
        result_updates: dict | None = None,
    ) -> None:
        with get_session(self.db_path) as session:
            run = session.exec(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)).one()
            allowed = ALLOWED_STATUS_TRANSITIONS.get(run.status, set())
            if next_status not in allowed:
                raise ValueError(f"非法状态迁移：{run.status} -> {next_status}")
            result = json.loads(run.result_json or "{}")
            if result_updates is not None:
                for key, value in result_updates.items():
                    if key != "status_history":
                        result[key] = value
            history = result.setdefault("status_history", [])
            if not history:
                history.append(run.status)
            history.append(next_status)
            run.status = next_status
            run.result_json = json.dumps(result, ensure_ascii=False)
            session.add(run)
            session.commit()

    def _append_step(
        self,
        run_id: str,
        step_name: str,
        status: str,
        summary: str,
        payload: dict,
    ) -> None:
        with get_session(self.db_path) as session:
            session.add(
                AgentRunStepRecord(
                    run_id=run_id,
                    step_name=step_name,
                    status=status,
                    summary=summary,
                    payload_json=json.dumps(payload, ensure_ascii=False),
                )
            )
            session.commit()

    def _load_run_record(self, run_id: str) -> AgentRunRecord:
        with get_session(self.db_path) as session:
            run = session.exec(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id)).first()
            if run is None:
                raise ValueError(f"未找到运行 {run_id}")
            return run

    def _load_latest_run_record(self, status: str | None = None) -> AgentRunRecord:
        with get_session(self.db_path) as session:
            statement = select(AgentRunRecord)
            if status is not None:
                statement = statement.where(AgentRunRecord.status == status)
            runs = session.exec(statement).all()
            if not runs:
                label = f"状态为 {status} 的 AgentRun" if status else "AgentRun"
                raise ValueError(f"未找到{label}")
            return max(runs, key=lambda run: (run.created_at, run.id or 0))
