from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import OpsTask
from ecommerce_ops_agent.tools.registry import ToolRegistry


def test_tool_registry_creates_restock_task(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)

    registry = ToolRegistry(db_path)
    action = ActionProposal(
        action_id="ACT-RESTOCK-SKU-A",
        action_type="create_restock_task",
        risk_level="high",
        target_ref="SKU-A",
        params={"sku": "SKU-A", "suggested_quantity": 120},
        reason="库存风险",
        requires_approval=True,
    )

    result = registry.execute(action)

    assert result.success is True
    with get_session(db_path) as session:
        tasks = session.exec(select(OpsTask)).all()
    assert len(tasks) == 1
    assert tasks[0].sku == "SKU-A"
