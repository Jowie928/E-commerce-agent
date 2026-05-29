from pathlib import Path

from fastapi.testclient import TestClient

from ecommerce_ops_agent.api import create_api_app
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_api_creates_runtime_run_and_approves_it(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    create_response = client.post(
        "/agent/runs",
        json={"goal": "检查库存并提出补货建议"},
    )
    assert create_response.status_code == 200
    created = create_response.json()
    assert created["status"] == "waiting_for_approval"
    assert "ACT-RESTOCK-SKU-A" in created["action_ids"]

    run_id = created["run_id"]
    read_response = client.get(f"/agent/runs/{run_id}")
    assert read_response.status_code == 200
    assert read_response.json()["run_id"] == run_id
    assert read_response.json()["result"]["status_history"] == [
        "created",
        "running",
        "waiting_for_approval",
    ]

    events_response = client.get(f"/agent/runs/{run_id}/events")
    assert events_response.status_code == 200
    events = events_response.json()["events"]
    assert events[0]["event_type"] == "observe_inventory"
    assert events[-1]["event_type"] == "wait_for_approval"

    approve_response = client.post(
        f"/agent/runs/{run_id}/approve",
        json={"action_id": "ACT-RESTOCK-SKU-A"},
    )
    assert approve_response.status_code == 200
    approved = approve_response.json()
    assert approved["status"] == "completed"
    assert approved["approved_action_id"] == "ACT-RESTOCK-SKU-A"

    tasks_response = client.get("/tasks")
    assert tasks_response.status_code == 200
    assert tasks_response.json()["tasks"][0]["task_id"] == "TASK-ACT-RESTOCK-SKU-A"


def test_api_exposes_trigger_latest_run_and_inbox(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    trigger_response = client.post("/agent/runs/trigger")

    assert trigger_response.status_code == 200
    triggered = trigger_response.json()
    assert triggered["triggered"] is True
    assert triggered["run"]["status"] == "waiting_for_approval"

    latest_response = client.get("/agent/runs/latest")
    assert latest_response.status_code == 200
    assert latest_response.json()["run_id"] == triggered["run"]["run_id"]

    inbox_response = client.get("/agent/inbox")
    assert inbox_response.status_code == 200
    inbox = inbox_response.json()
    assert inbox["waiting_runs_count"] == 1
    assert inbox["waiting_actions_count"] == 2
    assert "ACT-RESTOCK-SKU-A" in inbox["waiting_runs"][0]["action_ids"]

    skipped_response = client.post("/agent/runs/trigger")
    assert skipped_response.status_code == 200
    skipped = skipped_response.json()
    assert skipped["triggered"] is False
    assert skipped["skipped"] is True
    assert skipped["existing_waiting_run_ids"] == [triggered["run"]["run_id"]]


def test_api_agent_run_uses_shell(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    response = client.post("/agent/run", json={"goal": "检查库存并提出补货建议"})

    assert response.status_code == 200
    body = response.json()
    assert body["route"]["intent"] == "inventory_check"
    assert body["route"]["supported"] is True
    assert body["run"]["status"] == "waiting_for_approval"
    assert "ACT-RESTOCK-SKU-A" in body["run"]["action_ids"]
