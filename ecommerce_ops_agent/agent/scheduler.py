from datetime import datetime, timedelta
from pathlib import Path
from time import sleep

from pydantic import BaseModel
from sqlmodel import select

from ecommerce_ops_agent.agent.worker import AgentWorker, DEFAULT_WORKER_GOAL, WorkerTriggerResult
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import AgentScheduleRecord, utc_now


class AgentScheduleView(BaseModel):
    schedule_id: str
    enabled: bool
    interval_seconds: int
    goal: str
    next_run_at: datetime | None
    last_run_at: datetime | None
    updated_at: datetime


class AgentScheduler:
    """持久化调度器：决定什么时候调用 AgentWorker。"""

    def __init__(
        self,
        db_path: Path,
        trace_path: Path,
        default_interval_seconds: int = 300,
        default_goal: str = DEFAULT_WORKER_GOAL,
    ) -> None:
        self.db_path = db_path
        self.trace_path = trace_path
        self.default_interval_seconds = default_interval_seconds
        self.default_goal = default_goal

    def get_schedule(self) -> AgentScheduleView:
        with get_session(self.db_path) as session:
            schedule = self._get_or_create_schedule(session)
            return self._to_view(schedule)

    def update_schedule(
        self,
        *,
        enabled: bool | None = None,
        interval_seconds: int | None = None,
        goal: str | None = None,
    ) -> AgentScheduleView:
        now = utc_now()
        with get_session(self.db_path) as session:
            schedule = self._get_or_create_schedule(session)
            if interval_seconds is not None:
                if interval_seconds <= 0:
                    raise ValueError("interval_seconds 必须大于 0")
                schedule.interval_seconds = interval_seconds
            if goal is not None:
                cleaned_goal = goal.strip()
                if not cleaned_goal:
                    raise ValueError("goal 不能为空")
                schedule.goal = cleaned_goal
            if enabled is not None:
                schedule.enabled = enabled
                schedule.next_run_at = now if enabled else None
            schedule.updated_at = now
            session.add(schedule)
            session.commit()
            session.refresh(schedule)
            return self._to_view(schedule)

    def pause(self) -> AgentScheduleView:
        return self.update_schedule(enabled=False)

    def resume(self) -> AgentScheduleView:
        return self.update_schedule(enabled=True)

    def run_now(self, force: bool = False) -> WorkerTriggerResult:
        schedule = self.get_schedule()
        try:
            return AgentWorker(db_path=self.db_path, trace_path=self.trace_path).trigger_once(
                goal=schedule.goal,
                force=force,
                trigger_type="scheduled",
                max_retries=2,
            )
        finally:
            self._mark_run_attempt(interval_seconds=schedule.interval_seconds)

    def run_due_once(self) -> WorkerTriggerResult | None:
        schedule = self.get_schedule()
        now = utc_now()
        if not schedule.enabled:
            return None
        if schedule.next_run_at is not None and schedule.next_run_at > now:
            return None
        return self.run_now(force=False)

    def run_loop(
        self,
        poll_seconds: int = 5,
        max_cycles: int | None = None,
    ) -> list[WorkerTriggerResult]:
        results: list[WorkerTriggerResult] = []
        cycles = 0
        while max_cycles is None or cycles < max_cycles:
            result = self.run_due_once()
            if result is not None:
                results.append(result)
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break
            sleep(poll_seconds)
        return results

    def _mark_run_attempt(self, interval_seconds: int) -> None:
        now = utc_now()
        with get_session(self.db_path) as session:
            schedule = self._get_or_create_schedule(session)
            schedule.last_run_at = now
            schedule.next_run_at = now + timedelta(seconds=interval_seconds)
            schedule.updated_at = now
            session.add(schedule)
            session.commit()

    def _get_or_create_schedule(self, session) -> AgentScheduleRecord:
        schedule = session.exec(
            select(AgentScheduleRecord).where(AgentScheduleRecord.schedule_id == "default")
        ).first()
        if schedule is not None:
            return schedule
        schedule = AgentScheduleRecord(
            schedule_id="default",
            enabled=False,
            interval_seconds=self.default_interval_seconds,
            goal=self.default_goal,
        )
        session.add(schedule)
        session.commit()
        session.refresh(schedule)
        return schedule

    def _to_view(self, schedule: AgentScheduleRecord) -> AgentScheduleView:
        return AgentScheduleView(
            schedule_id=schedule.schedule_id,
            enabled=schedule.enabled,
            interval_seconds=schedule.interval_seconds,
            goal=schedule.goal,
            next_run_at=schedule.next_run_at,
            last_run_at=schedule.last_run_at,
            updated_at=schedule.updated_at,
        )
