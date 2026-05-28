import json
from pathlib import Path

from sqlmodel import select

import ecommerce_ops_agent.app as app_module
from ecommerce_ops_agent.app import explain_sku
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentDecision
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def _memory_dir(tmp_path: Path) -> Path:
    memory_dir = tmp_path / "memory"
    memory_dir.mkdir()
    (memory_dir / "sku_notes.yaml").write_text(
        "SKU-A:\n  priority: true\n  note: 高毛利重点品，缺货风险需要优先处理\n",
        encoding="utf-8",
    )
    return memory_dir


def test_explain_sku_includes_sku_memory_note(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    memory_dir = _memory_dir(tmp_path)

    explanation = explain_sku(
        db_path=db_path,
        trace_path=trace_path,
        sku="SKU-A",
        memory_dir=memory_dir,
    )

    assert any("高毛利重点品" in note for note in explanation.memory_notes)
    assert "业务记忆：高毛利重点品，缺货风险需要优先处理" in explanation.explanation


def test_answer_question_routes_why_question_to_explain(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    memory_dir = _memory_dir(tmp_path)

    answer_question = getattr(app_module, "answer_question")
    response = answer_question(
        db_path=db_path,
        trace_path=trace_path,
        question="SKU-A 为什么有风险？",
        memory_dir=memory_dir,
    )

    assert response.intent == "explain_sku"
    assert response.sku == "SKU-A"
    assert "供应缺口约 14.0 天" in response.answer
    assert "高毛利重点品" in response.answer


def test_generate_report_summarizes_tick_and_pending_tasks(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)

    generate_report = getattr(app_module, "generate_report")
    report = generate_report(db_path=db_path, trace_path=trace_path)

    assert report.scanned_skus == 3
    assert report.high_risk_alerts >= 1
    assert report.actions >= 1
    assert report.pending_tasks == 0
    assert "高风险" in report.summary
    assert "ACT-RESTOCK-SKU-A" in report.summary
    assert "SUP-1" in report.summary
    assert "补货 200 件" in report.summary


def test_reject_action_records_trace_and_decision_history(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)

    reject_action = getattr(app_module, "reject_action")
    result = reject_action(
        db_path=db_path,
        trace_path=trace_path,
        action_id="ACT-RESTOCK-SKU-A",
        reason="先人工复核供应商库存",
    )

    assert result.outcome == "rejected"
    assert result.action_id == "ACT-RESTOCK-SKU-A"
    assert "已拒绝动作 ACT-RESTOCK-SKU-A" in result.message

    with get_session(db_path) as session:
        decisions = session.exec(select(AgentDecision)).all()

    assert len(decisions) == 1
    assert decisions[0].decision_type == "action_rejected"
    assert decisions[0].target_ref == "ACT-RESTOCK-SKU-A"
    assert decisions[0].outcome == "rejected"
    assert decisions[0].reason == "先人工复核供应商库存"

    events = [
        json.loads(line)
        for line in trace_path.read_text(encoding="utf-8").splitlines()
    ]
    assert any(event["event_type"] == "action_rejected" for event in events)
