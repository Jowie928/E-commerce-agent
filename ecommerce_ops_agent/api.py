from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel
from sqlmodel import select

from ecommerce_ops_agent.agent.inbox import get_agent_inbox
from ecommerce_ops_agent.agent.runtime import AgentRuntime
from ecommerce_ops_agent.agent.scheduler import AgentScheduler
from ecommerce_ops_agent.agent.shell import AgentShell
from ecommerce_ops_agent.agent.worker import AgentWorker, DEFAULT_WORKER_GOAL
from ecommerce_ops_agent.app import (
    cancel_task,
    complete_task,
    list_tasks,
)
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import WorkerJobRecord


class CreateRunRequest(BaseModel):
    goal: str


class RunAgentRequest(BaseModel):
    goal: str


class TriggerRunRequest(BaseModel):
    goal: str = DEFAULT_WORKER_GOAL
    force: bool = False


class UpdateScheduleRequest(BaseModel):
    enabled: bool | None = None
    interval_seconds: int | None = None
    goal: str | None = None


class RunScheduleNowRequest(BaseModel):
    force: bool = False


class ApproveRunRequest(BaseModel):
    action_id: str


class CompleteTaskRequest(BaseModel):
    actual_quantity: int
    note: str = "用户标记完成"


class CancelTaskRequest(BaseModel):
    reason: str


def create_api_app(db_path: Path, trace_path: Path, api_token: str | None = None) -> FastAPI:
    app = FastAPI(title="E-commerce Ops Agent API")

    def require_auth(x_agent_token: str | None = Header(default=None, alias="X-Agent-Token")) -> None:
        if api_token and x_agent_token != api_token:
            raise HTTPException(status_code=401, detail="Invalid or missing API token")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    def ready(_auth: None = Depends(require_auth)) -> dict:
        try:
            with get_session(db_path) as session:
                session.exec(select(WorkerJobRecord)).first()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return {"status": "ready", "database": "ok", "config": "ok"}

    @app.post("/agent/run")
    def run_agent(request: RunAgentRequest, _auth: None = Depends(require_auth)) -> dict:
        try:
            return AgentShell(db_path=db_path, trace_path=trace_path).run(request.goal).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/agent/runs")
    def create_run(request: CreateRunRequest, _auth: None = Depends(require_auth)) -> dict:
        return AgentRuntime(db_path=db_path, trace_path=trace_path).start_run(
            goal=request.goal
        ).model_dump()

    @app.post("/agent/runs/trigger")
    def trigger_run(
        request: TriggerRunRequest | None = None,
        _auth: None = Depends(require_auth),
    ) -> dict:
        request = request or TriggerRunRequest()
        return AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once(
            goal=request.goal,
            force=request.force,
        ).model_dump()

    @app.get("/agent/runs/latest")
    def latest_run(_auth: None = Depends(require_auth)) -> dict:
        try:
            return AgentRuntime(db_path=db_path, trace_path=trace_path).get_latest_run().model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/agent/inbox")
    def get_inbox(_auth: None = Depends(require_auth)) -> dict:
        return get_agent_inbox(db_path).model_dump()

    @app.get("/agent/schedule")
    def get_schedule(_auth: None = Depends(require_auth)) -> dict:
        return AgentScheduler(db_path=db_path, trace_path=trace_path).get_schedule().model_dump()

    @app.put("/agent/schedule")
    def update_schedule(
        request: UpdateScheduleRequest,
        _auth: None = Depends(require_auth),
    ) -> dict:
        try:
            return AgentScheduler(db_path=db_path, trace_path=trace_path).update_schedule(
                enabled=request.enabled,
                interval_seconds=request.interval_seconds,
                goal=request.goal,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/agent/schedule/pause")
    def pause_schedule(_auth: None = Depends(require_auth)) -> dict:
        return AgentScheduler(db_path=db_path, trace_path=trace_path).pause().model_dump()

    @app.post("/agent/schedule/resume")
    def resume_schedule(_auth: None = Depends(require_auth)) -> dict:
        return AgentScheduler(db_path=db_path, trace_path=trace_path).resume().model_dump()

    @app.post("/agent/schedule/run-now")
    def run_schedule_now(
        request: RunScheduleNowRequest | None = None,
        _auth: None = Depends(require_auth),
    ) -> dict:
        request = request or RunScheduleNowRequest()
        return AgentScheduler(db_path=db_path, trace_path=trace_path).run_now(
            force=request.force,
        ).model_dump()

    @app.get("/agent/worker/status")
    def get_worker_status(_auth: None = Depends(require_auth)) -> dict:
        recent_jobs = _list_worker_jobs(db_path=db_path, limit=5)
        latest_job = recent_jobs[0] if recent_jobs else None
        return {
            "latest_job": _job_to_dict(latest_job) if latest_job is not None else None,
            "recent_jobs": [_job_to_dict(job) for job in recent_jobs],
        }

    @app.get("/agent/worker/jobs")
    def get_worker_jobs(limit: int = 10, _auth: None = Depends(require_auth)) -> dict:
        bounded_limit = max(1, min(limit, 100))
        return {
            "jobs": [
                _job_to_dict(job)
                for job in _list_worker_jobs(db_path=db_path, limit=bounded_limit)
            ]
        }

    @app.post("/agent/worker/jobs/{job_id}/retry")
    def retry_worker_job(job_id: str, _auth: None = Depends(require_auth)) -> dict:
        try:
            return AgentWorker(db_path=db_path, trace_path=trace_path).retry_failed_job(job_id).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/agent/runs/{run_id}")
    def get_run(run_id: str, _auth: None = Depends(require_auth)) -> dict:
        try:
            return AgentRuntime(db_path=db_path, trace_path=trace_path).get_run(
                run_id
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/agent/runs/{run_id}/events")
    def get_run_events(run_id: str, _auth: None = Depends(require_auth)) -> dict:
        try:
            events = AgentRuntime(db_path=db_path, trace_path=trace_path).get_events(run_id)
            return {
                "run_id": run_id,
                "events": [event.model_dump() for event in events],
            }
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/agent/runs/{run_id}/approve")
    def approve_run(
        run_id: str,
        request: ApproveRunRequest,
        _auth: None = Depends(require_auth),
        x_agent_actor: str = Header(default="api", alias="X-Agent-Actor"),
        x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    ) -> dict:
        try:
            return AgentRuntime(db_path=db_path, trace_path=trace_path).approve_run(
                run_id=run_id,
                action_id=request.action_id,
                actor=x_agent_actor,
                source="api",
                request_id=x_request_id,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/tasks")
    def get_tasks(status: str | None = None, _auth: None = Depends(require_auth)) -> dict:
        return list_tasks(db_path=db_path, status=status).model_dump()

    @app.post("/tasks/{task_id}/complete")
    def complete(
        task_id: str,
        request: CompleteTaskRequest,
        _auth: None = Depends(require_auth),
        x_agent_actor: str = Header(default="api", alias="X-Agent-Actor"),
        x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    ) -> dict:
        try:
            return complete_task(
                db_path=db_path,
                trace_path=trace_path,
                task_id=task_id,
                actual_quantity=request.actual_quantity,
                note=request.note,
                actor=x_agent_actor,
                source="api",
                request_id=x_request_id,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/cancel")
    def cancel(
        task_id: str,
        request: CancelTaskRequest,
        _auth: None = Depends(require_auth),
        x_agent_actor: str = Header(default="api", alias="X-Agent-Actor"),
        x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
    ) -> dict:
        try:
            return cancel_task(
                db_path=db_path,
                trace_path=trace_path,
                task_id=task_id,
                reason=request.reason,
                actor=x_agent_actor,
                source="api",
                request_id=x_request_id,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return app


def _list_worker_jobs(db_path: Path, limit: int) -> list[WorkerJobRecord]:
    with get_session(db_path) as session:
        jobs = session.exec(select(WorkerJobRecord)).all()
    return sorted(
        jobs,
        key=lambda job: (job.started_at, job.id or 0),
        reverse=True,
    )[:limit]


def _job_to_dict(job: WorkerJobRecord) -> dict:
    return {
        "job_id": job.job_id,
        "trigger_type": job.trigger_type,
        "status": job.status,
        "run_id": job.run_id,
        "skipped_reason": job.skipped_reason,
        "error_message": job.error_message,
        "retry_count": job.retry_count,
        "max_retries": job.max_retries,
        "retry_of_job_id": job.retry_of_job_id,
        "started_at": job.started_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }
