from pathlib import Path

from pydantic import BaseModel, Field

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.tools.ops_tasks import create_restock_task


class ToolResult(BaseModel):
    """工具执行结果。

    success: 是否执行成功。
    message: 给用户看的结果。
    output: 给程序继续使用的结构化结果，例如 task_id。
    """

    success: bool
    message: str
    output: dict = Field(default_factory=dict)


class ToolRegistry:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        # 这是工具白名单。
        # Agent（助理程序）只能执行这里注册过的 action_type（动作类型）。
        # 其他动作即使被构造出来，也不会被执行。
        self._tools = {
            "create_restock_task": create_restock_task,
        }

    def execute(self, action: ActionProposal) -> ToolResult:
        """把已经批准的动作分发给具体工具函数。"""
        tool = self._tools.get(action.action_type)
        if tool is None:
            # 这里是执行层的兜底保护。
            # 即使前面的 Guardrail 漏掉了未注册动作，ToolRegistry 也不会执行它。
            return ToolResult(success=False, message=f"工具 {action.action_type} 未注册")
        return tool(self.db_path, action)
