from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlmodel import select

from ecommerce_ops_agent.agent.worker import AgentWorker
from ecommerce_ops_agent.api import create_api_app
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AuditLogRecord, WorkerJobRecord, WorkerLockRecord, utc_now
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "prod.db"
    trace_path = tmp_path / "prod-trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_api_requires_token_when_configured(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(
        create_api_app(db_path=db_path, trace_path=trace_path, api_token="secret-token")
    )

    assert client.get("/health").status_code == 200
    assert client.get("/agent/inbox").status_code == 401
    assert client.get("/agent/inbox", headers={"X-Agent-Token": "wrong"}).status_code == 401

    response = client.get("/agent/inbox", headers={"X-Agent-Token": "secret-token"})

    assert response.status_code == 200
    assert response.json()["waiting_runs_count"] == 0


def test_ready_and_worker_status_report_database_and_latest_job(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    worker_result = AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once()
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    ready = client.get("/ready")
    worker_status = client.get("/agent/worker/status")

    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database": "ok", "config": "ok"}
    assert worker_status.status_code == 200
    assert worker_status.json()["latest_job"]["job_id"] == worker_result.job_id
    assert worker_status.json()["latest_job"]["status"] == "completed"


def test_worker_records_completed_and_skipped_jobs(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    worker = AgentWorker(db_path=db_path, trace_path=trace_path)

    first = worker.trigger_once()
    second = worker.trigger_once()

    assert first.triggered is True
    assert first.job_id.startswith("JOB-")
    assert second.skipped is True
    assert second.job_id.startswith("JOB-")

    with get_session(db_path) as session:
        jobs = session.exec(select(WorkerJobRecord).order_by(WorkerJobRecord.id)).all()
        locks = session.exec(select(WorkerLockRecord)).all()

    assert [job.status for job in jobs] == ["completed", "skipped"]
    assert jobs[0].run_id == first.run.run_id
    assert jobs[1].skipped_reason == "已有等待审批的 AgentRun，跳过本次后台触发。"
    assert locks == []


def test_worker_lock_prevents_concurrent_trigger(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    with get_session(db_path) as session:
        session.add(
            WorkerLockRecord(
                lock_name="agent_worker",
                owner="other-worker",
                acquired_at=utc_now(),
                expires_at=utc_now() + timedelta(minutes=5),
            )
        )
        session.commit()

    result = AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once()

    assert result.triggered is False
    assert result.skipped is True
    assert "运行锁" in result.reason

    with get_session(db_path) as session:
        jobs = session.exec(select(WorkerJobRecord)).all()

    assert len(jobs) == 1
    assert jobs[0].status == "skipped"
    assert jobs[0].skipped_reason == "已有 worker 运行锁，跳过本次后台触发。"


def test_worker_retries_failed_job_as_new_retry_job(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    with get_session(db_path) as session:
        session.add(
            WorkerJobRecord(
                job_id="JOB-FAILED",
                trigger_type="scheduled",
                status="failed",
                error_message="database unavailable",
                retry_count=0,
                max_retries=2,
                finished_at=utc_now(),
            )
        )
        session.commit()

    result = AgentWorker(db_path=db_path, trace_path=trace_path).retry_failed_job("JOB-FAILED")

    assert result.triggered is True
    assert result.job_id != "JOB-FAILED"
    with get_session(db_path) as session:
        retry_job = session.exec(
            select(WorkerJobRecord).where(WorkerJobRecord.job_id == result.job_id)
        ).one()

    assert retry_job.trigger_type == "retry"
    assert retry_job.retry_of_job_id == "JOB-FAILED"
    assert retry_job.retry_count == 1
    assert retry_job.max_retries == 2


def test_api_retries_failed_worker_job(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    with get_session(db_path) as session:
        session.add(
            WorkerJobRecord(
                job_id="JOB-FAILED",
                trigger_type="scheduled",
                status="failed",
                error_message="database unavailable",
                retry_count=0,
                max_retries=1,
                finished_at=utc_now(),
            )
        )
        session.commit()
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    response = client.post("/agent/worker/jobs/JOB-FAILED/retry")

    assert response.status_code == 200
    assert response.json()["triggered"] is True
    assert response.json()["job_id"].startswith("JOB-")


def test_api_approval_writes_audit_log_with_actor_and_request_id(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(
        create_api_app(db_path=db_path, trace_path=trace_path, api_token="secret-token")
    )
    headers = {
        "X-Agent-Token": "secret-token",
        "X-Agent-Actor": "alice",
        "X-Request-ID": "REQ-1",
    }
    triggered = client.post("/agent/runs/trigger", headers=headers).json()

    response = client.post(
        f"/agent/runs/{triggered['run']['run_id']}/approve",
        headers=headers,
        json={"action_id": "ACT-RESTOCK-SKU-A"},
    )

    assert response.status_code == 200
    with get_session(db_path) as session:
        audit = session.exec(select(AuditLogRecord)).one()

    assert audit.actor == "alice"
    assert audit.source == "api"
    assert audit.request_id == "REQ-1"
    assert audit.action == "approve_run"
    assert audit.target_ref == "ACT-RESTOCK-SKU-A"
    assert audit.run_id == triggered["run"]["run_id"]
