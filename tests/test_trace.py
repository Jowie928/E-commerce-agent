import json
from pathlib import Path

from ecommerce_ops_agent.observability.trace import TraceLogger


def test_trace_logger_writes_jsonl_events(tmp_path: Path):
    trace_path = tmp_path / "run.jsonl"
    logger = TraceLogger(trace_path)

    logger.write("tick_started", {"run_id": "RUN-1"})
    logger.write("tick_finished", {"alerts": 2})

    lines = trace_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["event_type"] == "tick_started"
