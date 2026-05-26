from pathlib import Path

from pydantic import BaseModel, Field

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.tools.ops_tasks import create_restock_task


class ToolResult(BaseModel):
    success: bool
    message: str
    output: dict = Field(default_factory=dict)


class ToolRegistry:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._tools = {
            "create_restock_task": create_restock_task,
        }

    def execute(self, action: ActionProposal) -> ToolResult:
        tool = self._tools.get(action.action_type)
        if tool is None:
            return ToolResult(success=False, message=f"工具 {action.action_type} 未注册")
        return tool(self.db_path, action)
