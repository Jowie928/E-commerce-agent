from pathlib import Path

from ecommerce_ops_agent.evals.runner import run_evals


def test_eval_runner_reports_expected_stockout_case(tmp_path: Path):
    result = run_evals(tmp_path)

    assert result.total == 1
    assert result.passed == 1
    assert result.failed == 0
    assert result.details[0]["explanation_match"] is True
    assert result.details[0]["ask_match"] is True
    assert result.details[0]["report_match"] is True
    assert result.details[0]["restock_plan_match"] is True
    assert result.details[0]["task_lifecycle_match"] is True
    assert result.details[0]["memory_match"] is True
    assert result.details[0]["reject_match"] is True
