from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.app import run_tick
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.evals.cases import DEFAULT_CASES


class EvalResult(BaseModel):
    total: int
    passed: int
    failed: int
    details: list[dict]


def run_evals(work_dir: Path) -> EvalResult:
    details = []
    passed = 0
    work_dir.mkdir(parents=True, exist_ok=True)
    for case in DEFAULT_CASES:
        db_path = work_dir / f"{case.case_id}.db"
        trace_path = work_dir / f"{case.case_id}.jsonl"
        init_db(db_path)
        seed_demo_data(db_path)
        tick_result = run_tick(db_path=db_path, trace_path=trace_path)

        alert_match = any(
            alert.target_ref == case.expected_alert_target
            and alert.severity == case.expected_severity
            for alert in tick_result.alerts
        )
        action_match = any(
            action.action_type == case.expected_action_type
            and action.target_ref == case.expected_alert_target
            for action in tick_result.actions
        )
        ok = alert_match and action_match
        if ok:
            passed += 1
        details.append(
            {
                "case_id": case.case_id,
                "passed": ok,
                "alert_match": alert_match,
                "action_match": action_match,
            }
        )

    return EvalResult(
        total=len(DEFAULT_CASES),
        passed=passed,
        failed=len(DEFAULT_CASES) - passed,
        details=details,
    )
