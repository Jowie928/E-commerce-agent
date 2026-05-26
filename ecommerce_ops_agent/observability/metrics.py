import json
from pathlib import Path


def summarize_trace(trace_path: Path) -> dict:
    summary: dict[str, int] = {}
    latest_alerts = 0
    latest_actions = 0

    if not trace_path.exists():
        return {"latest_alerts": 0, "latest_actions": 0}

    for line in trace_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        event_type = event["event_type"]
        summary[event_type] = summary.get(event_type, 0) + 1
        if event_type == "tick_finished":
            payload = event.get("payload", {})
            latest_alerts = int(payload.get("alerts", 0))
            latest_actions = int(payload.get("actions", 0))

    summary["latest_alerts"] = latest_alerts
    summary["latest_actions"] = latest_actions
    return summary
