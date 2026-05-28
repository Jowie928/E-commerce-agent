from pathlib import Path

from ecommerce_ops_agent.app import answer_question, explain_sku, generate_report
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.llm.client import LLMConfig


class FakeLLMClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def generate_text(self, *, purpose: str, prompt: str) -> str:
        self.calls.append((purpose, prompt))
        return f"LLM润色结果[{purpose}]：请优先处理 SKU-A，但仍需人工审批。"


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_explain_sku_uses_llm_only_for_text_and_preserves_evidence(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    llm_client = FakeLLMClient()

    explanation = explain_sku(
        db_path=db_path,
        trace_path=trace_path,
        sku="SKU-A",
        llm_client=llm_client,
    )

    assert explanation.llm_used is True
    assert explanation.explanation.startswith("LLM润色结果[sku_explanation]")
    assert explanation.available_stock == 20
    assert explanation.days_until_stockout == 2.0
    assert explanation.recommended_action_id == "ACT-RESTOCK-SKU-A"
    assert llm_client.calls[0][0] == "sku_explanation"
    assert "当前可用库存 20" in llm_client.calls[0][1]
    assert "不要新增证据" in llm_client.calls[0][1]


def test_answer_question_uses_llm_without_changing_route(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    llm_client = FakeLLMClient()

    response = answer_question(
        db_path=db_path,
        trace_path=trace_path,
        question="SKU-A 为什么有风险？",
        llm_client=llm_client,
    )

    assert response.intent == "explain_sku"
    assert response.sku == "SKU-A"
    assert response.llm_used is True
    assert response.answer.startswith("LLM润色结果[sku_explanation]")


def test_generate_report_uses_llm_and_preserves_counts(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    llm_client = FakeLLMClient()

    report = generate_report(
        db_path=db_path,
        trace_path=trace_path,
        llm_client=llm_client,
    )

    assert report.llm_used is True
    assert report.summary.startswith("LLM润色结果[ops_report]")
    assert report.scanned_skus == 3
    assert report.high_risk_alerts >= 1
    assert "ACT-RESTOCK-SKU-A" in report.action_ids
    assert llm_client.calls[0][0] == "ops_report"


def test_llm_config_requires_api_key_and_model_when_enabled():
    config = LLMConfig(enabled=True)

    assert config.enabled is True
    assert config.is_configured is False
