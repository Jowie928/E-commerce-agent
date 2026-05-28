from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ecommerce_ops_agent.agent.runtime import AgentRuntime
from ecommerce_ops_agent.app import (
    cancel_task,
    complete_task,
    list_tasks,
)


class CreateRunRequest(BaseModel):
    goal: str


class ApproveRunRequest(BaseModel):
    action_id: str


class CompleteTaskRequest(BaseModel):
    actual_quantity: int
    note: str = "用户标记完成"


class CancelTaskRequest(BaseModel):
    reason: str


def create_api_app(db_path: Path, trace_path: Path) -> FastAPI:
    app = FastAPI(title="E-commerce Ops Agent API")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/agent/runs")
    def create_run(request: CreateRunRequest) -> dict:
        return AgentRuntime(db_path=db_path, trace_path=trace_path).start_run(
            goal=request.goal
        ).model_dump()

    @app.get("/agent/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        try:
            return AgentRuntime(db_path=db_path, trace_path=trace_path).get_run(
                run_id
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/agent/runs/{run_id}/events")
    def get_run_events(run_id: str) -> dict:
        try:
            events = AgentRuntime(db_path=db_path, trace_path=trace_path).get_events(run_id)
            return {
                "run_id": run_id,
                "events": [event.model_dump() for event in events],
            }
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/agent/runs/{run_id}/approve")
    def approve_run(run_id: str, request: ApproveRunRequest) -> dict:
        try:
            return AgentRuntime(db_path=db_path, trace_path=trace_path).approve_run(
                run_id=run_id,
                action_id=request.action_id,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/tasks")
    def get_tasks(status: str | None = None) -> dict:
        return list_tasks(db_path=db_path, status=status).model_dump()

    @app.post("/tasks/{task_id}/complete")
    def complete(task_id: str, request: CompleteTaskRequest) -> dict:
        try:
            return complete_task(
                db_path=db_path,
                trace_path=trace_path,
                task_id=task_id,
                actual_quantity=request.actual_quantity,
                note=request.note,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/tasks/{task_id}/cancel")
    def cancel(task_id: str, request: CancelTaskRequest) -> dict:
        try:
            return cancel_task(
                db_path=db_path,
                trace_path=trace_path,
                task_id=task_id,
                reason=request.reason,
            ).model_dump()
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return app
