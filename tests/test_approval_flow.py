import json
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.app import approve_action, run_tick
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import OpsTask
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_approve_action_executes_restock_task(tmp_path: Path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    tick_result = run_tick(db_path=db_path, trace_path=trace_path)
    action_id = tick_result.actions[0].action_id

    result = approve_action(db_path=db_path, trace_path=trace_path, action_id=action_id)

    assert result.success is True
    with get_session(db_path) as session:
        tasks = session.exec(select(OpsTask)).all()
    assert len(tasks) == 1
    payload = json.loads(tasks[0].payload_json)
    assert payload["suggested_quantity"] == 200
    assert payload["supplier_code"] == "SUP-1"
