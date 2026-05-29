import json
from pathlib import Path

from pydantic import BaseModel, Field
from sqlmodel import select

from ecommerce_ops_agent.agent.runtime import AgentRunStatus
from ecommerce_ops_agent.agent.schemas import OpsTaskView
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import AgentRunRecord, OpsTask


class InboxRunView(BaseModel):
    run_id: str
    goal: str
    status: str
    action_ids: list[str] = Field(default_factory=list)


class AgentInboxView(BaseModel):
    waiting_runs_count: int
    waiting_actions_count: int
    pending_tasks_count: int
    waiting_runs: list[InboxRunView] = Field(default_factory=list)
    pending_tasks: list[OpsTaskView] = Field(default_factory=list)


def get_agent_inbox(db_path: Path) -> AgentInboxView:
    """汇总当前需要人处理的 AgentRun 和 OpsTask。"""
    with get_session(db_path) as session:
        waiting_runs = session.exec(
            select(AgentRunRecord)
            .where(AgentRunRecord.status == AgentRunStatus.WAITING_FOR_APPROVAL)
            .order_by(AgentRunRecord.id)
        ).all()
        pending_tasks = session.exec(
            select(OpsTask)
            .where(OpsTask.status == "pending")
            .order_by(OpsTask.id)
        ).all()

    run_views = [_run_to_inbox_view(run) for run in waiting_runs]
    task_views = [_task_to_view(task) for task in pending_tasks]
    return AgentInboxView(
        waiting_runs_count=len(run_views),
        waiting_actions_count=sum(len(run.action_ids) for run in run_views),
        pending_tasks_count=len(task_views),
        waiting_runs=run_views,
        pending_tasks=task_views,
    )


def _run_to_inbox_view(run: AgentRunRecord) -> InboxRunView:
    result = json.loads(run.result_json or "{}")
    return InboxRunView(
        run_id=run.run_id,
        goal=run.goal,
        status=run.status,
        action_ids=result.get("action_ids", []),
    )


def _task_to_view(task: OpsTask) -> OpsTaskView:
    payload = json.loads(task.payload_json or "{}")
    return OpsTaskView(
        task_id=task.task_id,
        task_type=task.task_type,
        sku=task.sku,
        status=task.status,
        suggested_quantity=payload.get("suggested_quantity"),
        supplier_code=payload.get("supplier_code"),
        payload=payload,
    )
