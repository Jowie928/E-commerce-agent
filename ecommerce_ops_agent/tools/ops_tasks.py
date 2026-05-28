import json
from pathlib import Path

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import OpsTask


def create_restock_task(db_path: Path, action: ActionProposal):
    """把已批准的补货建议写成 OpsTask。

    这是当前版本真正写入业务表的地方。
    tick/explain 都不会走到这里，只有 approve 后 ToolRegistry 才会调用它。
    """
    from ecommerce_ops_agent.tools.registry import ToolResult

    task_id = f"TASK-{action.action_id}"
    # OpsTask 是用户批准后才产生的运营任务。
    # payload_json 保存原始参数，source_ref 保存证据来源，方便后续审计。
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
