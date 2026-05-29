from pathlib import Path
from time import sleep
from datetime import timedelta
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlmodel import select

from ecommerce_ops_agent.agent.inbox import get_agent_inbox
from ecommerce_ops_agent.agent.runtime import AgentRunView, AgentRuntime
from ecommerce_ops_agent.agent.shell import AgentShell
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import WorkerJobRecord, WorkerLockRecord, utc_now
from ecommerce_ops_agent.observability.trace import TraceLogger


DEFAULT_WORKER_GOAL = "检查库存并提出补货建议"


class WorkerTriggerResult(BaseModel):
    triggered: bool
    skipped: bool = False
    reason: str = ""
    run: AgentRunView | None = None
    existing_waiting_run_ids: list[str] = Field(default_factory=list)
    job_id: str = ""
    lock_acquired: bool = False


class AgentWorker:
    """后台工作器：按固定规则触发 AgentShell。"""

    def __init__(self, db_path: Path, trace_path: Path) -> None:
        self.db_path = db_path
        self.trace_path = trace_path
        self.runtime = AgentRuntime(db_path=db_path, trace_path=trace_path)
        self.trace = TraceLogger(trace_path)

    def trigger_once(
        self,
        goal: str = DEFAULT_WORKER_GOAL,
        force: bool = False,
        trigger_type: str = "manual",
        max_retries: int = 0,
        retry_count: int = 0,
        retry_of_job_id: str | None = None,
        lock_ttl_seconds: int = 300,
    ) -> WorkerTriggerResult:
        job_id = f"JOB-{uuid4().hex[:12].upper()}"
        self._save_job(
            job_id=job_id,
            trigger_type=trigger_type,
            status="started",
            max_retries=max_retries,
            retry_count=retry_count,
            retry_of_job_id=retry_of_job_id,
        )
        owner = job_id
        if not self._acquire_lock(owner=owner, ttl_seconds=lock_ttl_seconds):
            reason = "已有 worker 运行锁，跳过本次后台触发。"
            self._finish_job(job_id=job_id, status="skipped", skipped_reason=reason)
            self.trace.write("agent_worker_skipped", {"reason": reason, "job_id": job_id})
            return WorkerTriggerResult(
                triggered=False,
                skipped=True,
                reason=reason,
                job_id=job_id,
                lock_acquired=False,
            )
        try:
            inbox = get_agent_inbox(self.db_path)
            existing_waiting_run_ids = [run.run_id for run in inbox.waiting_runs]
            if existing_waiting_run_ids and not force:
                reason = "已有等待审批的 AgentRun，跳过本次后台触发。"
                self._finish_job(job_id=job_id, status="skipped", skipped_reason=reason)
                self.trace.write(
                    "agent_worker_skipped",
                    {
                        "reason": reason,
                        "job_id": job_id,
                        "existing_waiting_run_ids": existing_waiting_run_ids,
                    },
                )
                return WorkerTriggerResult(
                    triggered=False,
                    skipped=True,
                    reason=reason,
                    existing_waiting_run_ids=existing_waiting_run_ids,
                    job_id=job_id,
                    lock_acquired=True,
                )

            shell_result = AgentShell(db_path=self.db_path, trace_path=self.trace_path).run(
                goal=goal
            )
            run = shell_result.run
            if run is None:
                raise ValueError("AgentShell 未返回 AgentRun")
            self._finish_job(job_id=job_id, status="completed", run_id=run.run_id)
            self.trace.write(
                "agent_worker_triggered",
                {
                    "run_id": run.run_id,
                    "job_id": job_id,
                    "status": run.status,
                    "action_ids": run.action_ids,
                    "force": force,
                },
            )
            return WorkerTriggerResult(
                triggered=True,
                run=run,
                job_id=job_id,
                lock_acquired=True,
            )
        except Exception as exc:
            self._finish_job(job_id=job_id, status="failed", error_message=str(exc))
            self.trace.write(
                "agent_worker_failed",
                {"job_id": job_id, "error": str(exc)},
            )
            raise
        finally:
            self._release_lock(owner=owner)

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

    def retry_failed_job(
        self,
        job_id: str,
        goal: str = DEFAULT_WORKER_GOAL,
        force: bool = True,
    ) -> WorkerTriggerResult:
        with get_session(self.db_path) as session:
            failed_job = session.exec(
                select(WorkerJobRecord).where(WorkerJobRecord.job_id == job_id)
            ).first()
            if failed_job is None:
                raise ValueError(f"未找到 worker job {job_id}")
            if failed_job.status != "failed":
                raise ValueError(f"worker job {job_id} 当前状态不是 failed")
            if failed_job.retry_count >= failed_job.max_retries:
                raise ValueError(f"worker job {job_id} 已达到最大重试次数")
            retry_count = failed_job.retry_count + 1
            max_retries = failed_job.max_retries
        return self.trigger_once(
            goal=goal,
            force=force,
            trigger_type="retry",
            retry_count=retry_count,
            max_retries=max_retries,
            retry_of_job_id=job_id,
        )

    def _save_job(
        self,
        *,
        job_id: str,
        trigger_type: str,
        status: str,
        max_retries: int,
        retry_count: int,
        retry_of_job_id: str | None,
    ) -> None:
        with get_session(self.db_path) as session:
            session.add(
                WorkerJobRecord(
                    job_id=job_id,
                    trigger_type=trigger_type,
                    status=status,
                    max_retries=max_retries,
                    retry_count=retry_count,
                    retry_of_job_id=retry_of_job_id,
                )
            )
            session.commit()

    def _finish_job(
        self,
        *,
        job_id: str,
        status: str,
        run_id: str | None = None,
        skipped_reason: str | None = None,
        error_message: str | None = None,
    ) -> None:
        with get_session(self.db_path) as session:
            job = session.exec(select(WorkerJobRecord).where(WorkerJobRecord.job_id == job_id)).one()
            job.status = status
            job.run_id = run_id
            job.skipped_reason = skipped_reason
            job.error_message = error_message
            job.finished_at = utc_now()
            session.add(job)
            session.commit()

    def _acquire_lock(self, owner: str, ttl_seconds: int) -> bool:
        now = utc_now()
        expires_at = now + timedelta(seconds=ttl_seconds)
        with get_session(self.db_path) as session:
            lock = session.exec(
                select(WorkerLockRecord).where(WorkerLockRecord.lock_name == "agent_worker")
            ).first()
            if lock is not None and lock.expires_at > now:
                return False
            if lock is None:
                lock = WorkerLockRecord(
                    lock_name="agent_worker",
                    owner=owner,
                    acquired_at=now,
                    expires_at=expires_at,
                )
            else:
                lock.owner = owner
                lock.acquired_at = now
                lock.expires_at = expires_at
            session.add(lock)
            session.commit()
        return True

    def _release_lock(self, owner: str) -> None:
        with get_session(self.db_path) as session:
            lock = session.exec(
                select(WorkerLockRecord).where(
                    WorkerLockRecord.lock_name == "agent_worker",
                    WorkerLockRecord.owner == owner,
                )
            ).first()
            if lock is not None:
                session.delete(lock)
                session.commit()
