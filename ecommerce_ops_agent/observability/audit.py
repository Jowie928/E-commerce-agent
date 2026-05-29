import json
from pathlib import Path
from uuid import uuid4

from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import AuditLogRecord


def record_audit_event(
    db_path: Path,
    *,
    actor: str,
    source: str,
    action: str,
    target_ref: str,
    run_id: str | None = None,
    request_id: str | None = None,
    detail: dict | None = None,
) -> AuditLogRecord:
    event = AuditLogRecord(
        event_id=f"AUD-{uuid4().hex[:12].upper()}",
        actor=actor,
        source=source,
        action=action,
        target_ref=target_ref,
        run_id=run_id,
        request_id=request_id,
        detail_json=json.dumps(detail or {}, ensure_ascii=False),
    )
    with get_session(db_path) as session:
        session.add(event)
        session.commit()
        session.refresh(event)
        return event
