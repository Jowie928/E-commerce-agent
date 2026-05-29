from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.agent.inbox import get_agent_inbox
from ecommerce_ops_agent.agent.runtime import AgentRunStatus
from ecommerce_ops_agent.agent.worker import AgentWorker, DEFAULT_WORKER_GOAL
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentRunRecord
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "worker.db"
    trace_path = tmp_path / "worker-trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_worker_trigger_once_creates_waiting_agent_run(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)

    result = AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once()

    assert result.triggered is True
    assert result.skipped is False
    assert result.run is not None
    assert result.run.goal == DEFAULT_WORKER_GOAL
    assert result.run.status == AgentRunStatus.WAITING_FOR_APPROVAL
    assert "ACT-RESTOCK-SKU-A" in result.run.action_ids

    with get_session(db_path) as session:
        runs = session.exec(select(AgentRunRecord)).all()
    assert len(runs) == 1


def test_worker_skips_when_existing_run_waits_for_approval(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    worker = AgentWorker(db_path=db_path, trace_path=trace_path)
    first = worker.trigger_once()

    second = worker.trigger_once()

    assert second.triggered is False
    assert second.skipped is True
    assert second.run is None
    assert second.existing_waiting_run_ids == [first.run.run_id]
    assert "等待审批" in second.reason

    with get_session(db_path) as session:
        runs = session.exec(select(AgentRunRecord)).all()
    assert len(runs) == 1


def test_inbox_summarizes_waiting_runs_and_pending_tasks(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    worker = AgentWorker(db_path=db_path, trace_path=trace_path)
    triggered = worker.trigger_once()

    waiting_inbox = get_agent_inbox(db_path)

    assert waiting_inbox.waiting_runs_count == 1
    assert waiting_inbox.waiting_actions_count == 2
    assert waiting_inbox.pending_tasks_count == 0
    assert waiting_inbox.waiting_runs[0].run_id == triggered.run.run_id
    assert "ACT-RESTOCK-SKU-A" in waiting_inbox.waiting_runs[0].action_ids

    AgentWorker(db_path=db_path, trace_path=trace_path).runtime.approve_run(
        run_id=triggered.run.run_id,
        action_id="ACT-RESTOCK-SKU-A",
    )
    task_inbox = get_agent_inbox(db_path)

    assert task_inbox.waiting_runs_count == 0
    assert task_inbox.pending_tasks_count == 1
    assert task_inbox.pending_tasks[0].task_id == "TASK-ACT-RESTOCK-SKU-A"
