from pathlib import Path
from time import sleep

from pydantic import BaseModel, Field

from ecommerce_ops_agent.agent.inbox import get_agent_inbox
from ecommerce_ops_agent.agent.runtime import AgentRunView, AgentRuntime
from ecommerce_ops_agent.observability.trace import TraceLogger


DEFAULT_WORKER_GOAL = "检查库存并提出补货建议"


class WorkerTriggerResult(BaseModel):
    triggered: bool
    skipped: bool = False
    reason: str = ""
    run: AgentRunView | None = None
    existing_waiting_run_ids: list[str] = Field(default_factory=list)


class AgentWorker:
    """后台工作器：按固定规则触发 AgentRuntime。"""

    def __init__(self, db_path: Path, trace_path: Path) -> None:
        self.db_path = db_path
        self.trace_path = trace_path
        self.runtime = AgentRuntime(db_path=db_path, trace_path=trace_path)
        self.trace = TraceLogger(trace_path)

    def trigger_once(
        self,
        goal: str = DEFAULT_WORKER_GOAL,
        force: bool = False,
    ) -> WorkerTriggerResult:
        inbox = get_agent_inbox(self.db_path)
        existing_waiting_run_ids = [run.run_id for run in inbox.waiting_runs]
        if existing_waiting_run_ids and not force:
            reason = "已有等待审批的 AgentRun，跳过本次后台触发。"
            self.trace.write(
                "agent_worker_skipped",
                {
                    "reason": reason,
                    "existing_waiting_run_ids": existing_waiting_run_ids,
                },
            )
            return WorkerTriggerResult(
                triggered=False,
                skipped=True,
                reason=reason,
                existing_waiting_run_ids=existing_waiting_run_ids,
            )

        run = self.runtime.start_run(goal=goal)
        self.trace.write(
            "agent_worker_triggered",
            {
                "run_id": run.run_id,
                "status": run.status,
                "action_ids": run.action_ids,
                "force": force,
            },
        )
        return WorkerTriggerResult(triggered=True, run=run)

    def run_loop(
        self,
        interval_seconds: int,
        goal: str = DEFAULT_WORKER_GOAL,
        force: bool = False,
        max_cycles: int | None = None,
    ) -> list[WorkerTriggerResult]:
        results = []
        cycles = 0
        while max_cycles is None or cycles < max_cycles:
            results.append(self.trigger_once(goal=goal, force=force))
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break
            sleep(interval_seconds)
        return results
