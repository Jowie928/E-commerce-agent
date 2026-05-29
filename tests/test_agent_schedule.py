from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from ecommerce_ops_agent.agent.scheduler import AgentScheduler
from ecommerce_ops_agent.api import create_api_app
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentScheduleRecord, WorkerJobRecord, utc_now
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "schedule.db"
    trace_path = tmp_path / "schedule-trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_schedule_defaults_and_pause_resume_are_persisted(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    scheduler = AgentScheduler(
        db_path=db_path,
        trace_path=trace_path,
        default_interval_seconds=90,
        default_goal="自动巡检库存风险",
    )

    schedule = scheduler.get_schedule()
    resumed = scheduler.resume()
    paused = scheduler.pause()

    assert schedule.enabled is False
    assert schedule.interval_seconds == 90
    assert schedule.goal == "自动巡检库存风险"
    assert schedule.next_run_at is None
    assert resumed.enabled is True
    assert resumed.next_run_at is not None
    assert paused.enabled is False
    with get_session(db_path) as session:
        record = session.exec(select(AgentScheduleRecord)).one()
    assert record.schedule_id == "default"
    assert record.enabled is False
    assert record.interval_seconds == 90


def test_schedule_run_now_triggers_worker_and_updates_schedule(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    scheduler = AgentScheduler(
        db_path=db_path,
        trace_path=trace_path,
        default_interval_seconds=60,
        default_goal="自动巡检库存风险",
    )
    scheduler.update_schedule(enabled=True, interval_seconds=60, goal="自动巡检库存风险")

    result = scheduler.run_now(force=True)

    assert result.triggered is True
    assert result.job_id.startswith("JOB-")
    with get_session(db_path) as session:
        schedule = session.exec(select(AgentScheduleRecord)).one()
        job = session.exec(select(WorkerJobRecord)).one()
    assert schedule.last_run_at is not None
    assert schedule.next_run_at is not None
    assert schedule.next_run_at >= schedule.last_run_at + timedelta(seconds=60)
    assert job.trigger_type == "scheduled"
    assert job.run_id == result.run.run_id


def test_schedule_due_run_only_runs_when_enabled_and_due(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    scheduler = AgentScheduler(
        db_path=db_path,
        trace_path=trace_path,
        default_interval_seconds=120,
        default_goal="自动巡检库存风险",
    )
    scheduler.update_schedule(enabled=True, interval_seconds=120, goal="自动巡检库存风险")
    with get_session(db_path) as session:
        schedule = session.exec(select(AgentScheduleRecord)).one()
        schedule.next_run_at = utc_now() - timedelta(seconds=1)
        session.add(schedule)
        session.commit()

    first = scheduler.run_due_once()
    second = scheduler.run_due_once()

    assert first is not None
    assert first.triggered is True
    assert second is None
    with get_session(db_path) as session:
        jobs = session.exec(select(WorkerJobRecord)).all()
    assert len(jobs) == 1
    assert jobs[0].trigger_type == "scheduled"


def test_api_controls_schedule_and_lists_worker_jobs(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    initial = client.get("/agent/schedule")
    updated = client.put(
        "/agent/schedule",
        json={
            "enabled": True,
            "interval_seconds": 120,
            "goal": "自动巡检库存风险",
        },
    )
    run_now = client.post("/agent/schedule/run-now", json={"force": True})
    jobs = client.get("/agent/worker/jobs?limit=1")
    paused = client.post("/agent/schedule/pause")
    resumed = client.post("/agent/schedule/resume")

    assert initial.status_code == 200
    assert initial.json()["enabled"] is False
    assert updated.status_code == 200
    assert updated.json()["enabled"] is True
    assert updated.json()["interval_seconds"] == 120
    assert run_now.status_code == 200
    assert run_now.json()["triggered"] is True
    assert jobs.status_code == 200
    assert len(jobs.json()["jobs"]) == 1
    assert jobs.json()["jobs"][0]["trigger_type"] == "scheduled"
    assert paused.status_code == 200
    assert paused.json()["enabled"] is False
    assert resumed.status_code == 200
    assert resumed.json()["enabled"] is True
