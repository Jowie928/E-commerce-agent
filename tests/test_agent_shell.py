from pathlib import Path

import pytest
from sqlmodel import select

from ecommerce_ops_agent.agent.shell import AgentShell
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentRunRecord
from ecommerce_ops_agent.data.seed import seed_demo_data


def _seed_demo(tmp_path: Path) -> tuple[Path, Path]:
    db_path = tmp_path / "agent-shell.db"
    trace_path = tmp_path / "agent-shell-trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)
    return db_path, trace_path


def test_agent_shell_routes_inventory_goal_to_runtime_run(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)

    result = AgentShell(db_path=db_path, trace_path=trace_path).run("检查库存并提出补货建议")

    assert result.goal == "检查库存并提出补货建议"
    assert result.route.intent == "inventory_check"
    assert result.route.supported is True
    assert result.run is not None
    assert result.run.status == "waiting_for_approval"
    assert "ACT-RESTOCK-SKU-A" in result.run.action_ids


def test_agent_shell_rejects_unsupported_goal_without_creating_run(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)

    with pytest.raises(ValueError, match="暂不支持目标"):
        AgentShell(db_path=db_path, trace_path=trace_path).run("帮我处理退款")

    with get_session(db_path) as session:
        runs = session.exec(select(AgentRunRecord)).all()
    assert runs == []
