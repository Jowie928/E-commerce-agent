import json
from pathlib import Path

from sqlmodel import select

import ecommerce_ops_agent.app as app_module
from ecommerce_ops_agent.app import approve_action, explain_sku, reject_action, run_tick
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentDecision, AuditLogRecord, OpsTask
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_list_tasks_returns_pending_restock_task_after_approval(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    approve_action(db_path=db_path, trace_path=trace_path, action_id="ACT-RESTOCK-SKU-A")

    list_tasks = getattr(app_module, "list_tasks")
    result = list_tasks(db_path=db_path)

    assert len(result.tasks) == 1
    task = result.tasks[0]
    assert task.task_id == "TASK-ACT-RESTOCK-SKU-A"
    assert task.task_type == "restock"
    assert task.sku == "SKU-A"
    assert task.status == "pending"
    assert task.suggested_quantity == 200
    assert task.supplier_code == "SUP-1"


def test_complete_task_updates_status_payload_trace_and_decision(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    approve_action(db_path=db_path, trace_path=trace_path, action_id="ACT-RESTOCK-SKU-A")

    complete_task = getattr(app_module, "complete_task")
    result = complete_task(
        db_path=db_path,
        trace_path=trace_path,
        task_id="TASK-ACT-RESTOCK-SKU-A",
        actual_quantity=200,
        note="已向 SUP-1 下单",
    )

    assert result.task_id == "TASK-ACT-RESTOCK-SKU-A"
    assert result.status == "completed"
    assert "已完成任务 TASK-ACT-RESTOCK-SKU-A" in result.message
    with get_session(db_path) as session:
        task = session.exec(select(OpsTask)).one()
        decisions = session.exec(select(AgentDecision)).all()

    payload = json.loads(task.payload_json)
    assert task.status == "completed"
    assert payload["actual_quantity"] == 200
    assert payload["completion_note"] == "已向 SUP-1 下单"
    assert decisions[-1].decision_type == "task_completed"
    assert decisions[-1].target_ref == "TASK-ACT-RESTOCK-SKU-A"
    assert "task_completed" in trace_path.read_text(encoding="utf-8")


def test_cancel_task_updates_status_payload_trace_and_decision(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    approve_action(db_path=db_path, trace_path=trace_path, action_id="ACT-RESTOCK-SKU-A")

    cancel_task = getattr(app_module, "cancel_task")
    result = cancel_task(
        db_path=db_path,
        trace_path=trace_path,
        task_id="TASK-ACT-RESTOCK-SKU-A",
        reason="供应商库存需要人工复核",
    )

    assert result.task_id == "TASK-ACT-RESTOCK-SKU-A"
    assert result.status == "cancelled"
    assert "已取消任务 TASK-ACT-RESTOCK-SKU-A" in result.message
    with get_session(db_path) as session:
        task = session.exec(select(OpsTask)).one()
        decisions = session.exec(select(AgentDecision)).all()

    payload = json.loads(task.payload_json)
    assert task.status == "cancelled"
    assert payload["cancel_reason"] == "供应商库存需要人工复核"
    assert decisions[-1].decision_type == "task_cancelled"
    assert decisions[-1].target_ref == "TASK-ACT-RESTOCK-SKU-A"
    assert "task_cancelled" in trace_path.read_text(encoding="utf-8")


def test_tick_does_not_repeat_action_when_pending_task_exists(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    approve_action(db_path=db_path, trace_path=trace_path, action_id="ACT-RESTOCK-SKU-A")

    result = run_tick(db_path=db_path, trace_path=trace_path)

    assert all(action.target_ref != "SKU-A" for action in result.actions)
    assert any(action.target_ref == "SKU-C" for action in result.actions)


def test_explain_sku_mentions_existing_pending_task(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    approve_action(db_path=db_path, trace_path=trace_path, action_id="ACT-RESTOCK-SKU-A")

    explanation = explain_sku(db_path=db_path, trace_path=trace_path, sku="SKU-A")

    assert explanation.pending_task_id == "TASK-ACT-RESTOCK-SKU-A"
    assert explanation.pending_task_status == "pending"
    assert explanation.recommended_action_id is None
    assert "已有待处理补货任务 TASK-ACT-RESTOCK-SKU-A" in explanation.explanation


def test_action_and_task_mutations_write_audit_log(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    approve_action(
        db_path=db_path,
        trace_path=trace_path,
        action_id="ACT-RESTOCK-SKU-A",
        actor="operator-1",
        source="cli",
        request_id="REQ-APPROVE",
    )
    complete_task = getattr(app_module, "complete_task")
    complete_task(
        db_path=db_path,
        trace_path=trace_path,
        task_id="TASK-ACT-RESTOCK-SKU-A",
        actual_quantity=200,
        note="已向 SUP-1 下单",
        actor="operator-1",
        source="cli",
        request_id="REQ-COMPLETE",
    )
    reject_action(
        db_path=db_path,
        trace_path=trace_path,
        action_id="ACT-RESTOCK-SKU-C",
        reason="先复核",
        actor="operator-2",
        source="cli",
        request_id="REQ-REJECT",
    )

    with get_session(db_path) as session:
        audit_events = session.exec(select(AuditLogRecord).order_by(AuditLogRecord.id)).all()

    assert [event.action for event in audit_events] == [
        "approve_action",
        "complete_task",
        "reject_action",
    ]
    assert audit_events[0].actor == "operator-1"
    assert audit_events[0].target_ref == "ACT-RESTOCK-SKU-A"
    assert audit_events[1].request_id == "REQ-COMPLETE"
    assert audit_events[1].target_ref == "TASK-ACT-RESTOCK-SKU-A"
    assert audit_events[2].actor == "operator-2"
