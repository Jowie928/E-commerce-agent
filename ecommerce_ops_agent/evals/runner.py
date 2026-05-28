from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.app import (
    answer_question,
    approve_action,
    complete_task,
    explain_sku,
    generate_report,
    list_tasks,
    reject_action,
    run_tick,
)
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.evals.cases import DEFAULT_CASES


class EvalResult(BaseModel):
    total: int
    passed: int
    failed: int
    details: list[dict]


def run_evals(work_dir: Path, memory_dir: Path = Path("memory")) -> EvalResult:
    details = []
    passed = 0
    work_dir.mkdir(parents=True, exist_ok=True)
    for case in DEFAULT_CASES:
        db_path = work_dir / f"{case.case_id}.db"
        trace_path = work_dir / f"{case.case_id}.jsonl"
        seed_demo_data(db_path)
        tick_result = run_tick(db_path=db_path, trace_path=trace_path)

        alert_match = any(
            alert.target_ref == case.expected_alert_target
            and alert.severity == case.expected_severity
            for alert in tick_result.alerts
        )
        expected_action = next(
            (
                action
                for action in tick_result.actions
                if action.action_type == case.expected_action_type
                and action.target_ref == case.expected_alert_target
            ),
            None,
        )
        action_match = expected_action is not None
        restock_plan_match = (
            expected_action is not None
            and expected_action.params.get("suggested_quantity") == 200
            and expected_action.params.get("supplier_code") == "SUP-1"
            and expected_action.params.get("supplier_limited") is True
            and expected_action.params.get("unfilled_quantity") == 10
        )
        explanation = explain_sku(
            db_path=db_path,
            trace_path=trace_path,
            sku=case.expected_alert_target,
            memory_dir=memory_dir,
        )
        explanation_match = (
            explanation.available_stock > 0
            and explanation.daily_sales > 0
            and explanation.days_until_stockout is not None
            and explanation.lead_time_days > 0
            and explanation.suggested_quantity == 200
            and explanation.supplier_code == "SUP-1"
            and explanation.requires_approval is True
        )
        ask_response = answer_question(
            db_path=db_path,
            trace_path=trace_path,
            question=f"{case.expected_alert_target} 为什么有风险？",
            memory_dir=memory_dir,
        )
        report = generate_report(db_path=db_path, trace_path=trace_path)
        reject_result = reject_action(
            db_path=db_path,
            trace_path=trace_path,
            action_id=f"ACT-RESTOCK-{case.expected_alert_target}",
            reason="eval 验证拒绝记录",
        )
        approve_result = approve_action(
            db_path=db_path,
            trace_path=trace_path,
            action_id=f"ACT-RESTOCK-{case.expected_alert_target}",
        )
        task_list = list_tasks(db_path=db_path)
        complete_result = complete_task(
            db_path=db_path,
            trace_path=trace_path,
            task_id=f"TASK-ACT-RESTOCK-{case.expected_alert_target}",
            actual_quantity=200,
            note="eval 验证任务完成",
        )
        ask_match = (
            ask_response.intent == "explain_sku"
            and ask_response.sku == case.expected_alert_target
            and case.expected_alert_target in ask_response.answer
        )
        report_match = (
            report.scanned_skus > 0
            and report.high_risk_alerts >= 1
            and f"ACT-RESTOCK-{case.expected_alert_target}" in report.action_ids
        )
        memory_match = any("重点品" in note for note in explanation.memory_notes)
        reject_match = (
            reject_result.action_id == f"ACT-RESTOCK-{case.expected_alert_target}"
            and reject_result.outcome == "rejected"
        )
        task_lifecycle_match = (
            approve_result.success is True
            and any(
                task.task_id == f"TASK-ACT-RESTOCK-{case.expected_alert_target}"
                and task.status == "pending"
                for task in task_list.tasks
            )
            and complete_result.status == "completed"
        )
        ok = (
            alert_match
            and action_match
            and explanation_match
            and ask_match
            and report_match
            and restock_plan_match
            and task_lifecycle_match
            and memory_match
            and reject_match
        )
        if ok:
            passed += 1
        details.append(
            {
                "case_id": case.case_id,
                "passed": ok,
                "alert_match": alert_match,
                "action_match": action_match,
                "explanation_match": explanation_match,
                "ask_match": ask_match,
                "report_match": report_match,
                "restock_plan_match": restock_plan_match,
                "task_lifecycle_match": task_lifecycle_match,
                "memory_match": memory_match,
                "reject_match": reject_match,
            }
        )

    return EvalResult(
        total=len(DEFAULT_CASES),
        passed=passed,
        failed=len(DEFAULT_CASES) - passed,
        details=details,
    )
