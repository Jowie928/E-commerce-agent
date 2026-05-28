from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.agent.runtime import AgentRunStatus, AgentRuntime
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentRunRecord, AgentRunStepRecord, OpsTask
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_runtime_creates_run_steps_and_waits_for_approval(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)

    runtime = AgentRuntime(db_path=db_path, trace_path=trace_path)
    run = runtime.start_run(goal="检查库存并提出补货建议")

    assert run.run_id.startswith("RUN-")
    assert run.goal == "检查库存并提出补货建议"
    assert run.status == "waiting_for_approval"
    assert run.result["status_history"] == [
        AgentRunStatus.CREATED,
        AgentRunStatus.RUNNING,
        AgentRunStatus.WAITING_FOR_APPROVAL,
    ]
    assert "ACT-RESTOCK-SKU-A" in run.action_ids
    assert [step.step_name for step in run.steps] == [
        "observe_inventory",
        "detect_risk",
        "plan_action",
        "check_guardrail",
        "wait_for_approval",
    ]

    with get_session(db_path) as session:
        stored_run = session.exec(select(AgentRunRecord)).one()
        stored_steps = session.exec(select(AgentRunStepRecord)).all()

    assert stored_run.run_id == run.run_id
    assert stored_run.status == "waiting_for_approval"
    assert [step.step_name for step in stored_steps] == [
        "observe_inventory",
        "detect_risk",
        "plan_action",
        "check_guardrail",
        "wait_for_approval",
    ]


def test_runtime_approval_resumes_run_and_executes_tool(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    runtime = AgentRuntime(db_path=db_path, trace_path=trace_path)
    run = runtime.start_run(goal="检查库存并提出补货建议")

    resumed = runtime.approve_run(
        run_id=run.run_id,
        action_id="ACT-RESTOCK-SKU-A",
    )

    assert resumed.status == "completed"
    assert resumed.result["status_history"] == [
        AgentRunStatus.CREATED,
        AgentRunStatus.RUNNING,
        AgentRunStatus.WAITING_FOR_APPROVAL,
        AgentRunStatus.APPROVED,
        AgentRunStatus.EXECUTING,
        AgentRunStatus.COMPLETED,
    ]
    assert resumed.approved_action_id == "ACT-RESTOCK-SKU-A"
    assert resumed.tool_result_success is True
    assert resumed.steps[-1].step_name == "record_result"
    assert "execute_tool" in [step.step_name for step in resumed.steps]

    with get_session(db_path) as session:
        task = session.exec(select(OpsTask)).one()
        stored_run = session.exec(select(AgentRunRecord)).one()

    assert task.task_id == "TASK-ACT-RESTOCK-SKU-A"
    assert stored_run.status == "completed"


def test_runtime_exposes_step_events(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    runtime = AgentRuntime(db_path=db_path, trace_path=trace_path)
    run = runtime.start_run(goal="检查库存并提出补货建议")

    events = runtime.get_events(run.run_id)

    assert [event.event_type for event in events] == [
        "observe_inventory",
        "detect_risk",
        "plan_action",
        "check_guardrail",
        "wait_for_approval",
    ]
    assert events[0].summary == "读取 3 个 SKU 的库存上下文。"
    assert events[0].payload == {"scanned_skus": 3}
