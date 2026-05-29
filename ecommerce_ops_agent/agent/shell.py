from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.agent.runtime import AgentRunView, AgentRuntime


class GoalRoute(BaseModel):
    intent: str
    supported: bool
    reason: str = ""


class AgentShellResult(BaseModel):
    goal: str
    route: GoalRoute
    run: AgentRunView | None = None


class GoalRouter:
    """把用户目标分到当前 Agent 支持的能力上。"""

    def route(self, goal: str) -> GoalRoute:
        cleaned_goal = goal.strip()
        if not cleaned_goal:
            return GoalRoute(intent="unknown", supported=False, reason="目标不能为空。")

        inventory_keywords = ("库存", "补货", "断货", "SKU", "sku", "巡检")
        if any(keyword in cleaned_goal for keyword in inventory_keywords):
            return GoalRoute(
                intent="inventory_check",
                supported=True,
                reason="识别为库存巡检目标。",
            )

        return GoalRoute(
            intent="unsupported",
            supported=False,
            reason="当前只支持库存巡检目标。",
        )


class AgentShell:
    """Agent 的统一入口：先理解目标，再调用对应执行链路。"""

    def __init__(
        self,
        db_path: Path,
        trace_path: Path,
        router: GoalRouter | None = None,
    ) -> None:
        self.db_path = db_path
        self.trace_path = trace_path
        self.router = router or GoalRouter()

    def run(self, goal: str) -> AgentShellResult:
        route = self.router.route(goal)
        if not route.supported:
            raise ValueError(f"暂不支持目标：{goal}。{route.reason}")

        run = AgentRuntime(db_path=self.db_path, trace_path=self.trace_path).start_run(goal=goal)
        return AgentShellResult(goal=goal, route=route, run=run)
