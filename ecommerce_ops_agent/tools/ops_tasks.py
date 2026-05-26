import json
from pathlib import Path

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import OpsTask


def create_restock_task(db_path: Path, action: ActionProposal):
    from ecommerce_ops_agent.tools.registry import ToolResult

    task_id = f"TASK-{action.action_id}"
    task = OpsTask(
        task_id=task_id,
        task_type="restock",
        sku=str(action.params["sku"]),
        status="pending",
        payload_json=json.dumps(action.params, ensure_ascii=False),
        source_ref=",".join(item.source_ref for item in action.evidence),
    )
    with get_session(db_path) as session:
        session.add(task)
        session.commit()

    return ToolResult(
        success=True,
        message=f"已创建补货任务 {task_id}",
        output={"task_id": task_id},
    )
