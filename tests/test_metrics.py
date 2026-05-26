from pathlib import Path

from ecommerce_ops_agent.observability.metrics import summarize_trace
from ecommerce_ops_agent.observability.trace import TraceLogger


def test_summarize_trace_counts_events(tmp_path: Path):
    trace_path = tmp_path / "trace.jsonl"
    logger = TraceLogger(trace_path)
    logger.write("tick_started", {})
    logger.write("tick_finished", {"alerts": 2, "actions": 1})

    summary = summarize_trace(trace_path)

    assert summary["tick_started"] == 1
    assert summary["tick_finished"] == 1
    assert summary["latest_alerts"] == 2
