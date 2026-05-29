# V2.0 Simple Agent Shell Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 增加一个简单真实的 Agent 统一入口，让用户、API、后台触发都先把目标交给 Agent，再由 Agent 决定能不能执行库存巡检。

**Architecture:** 新增 `AgentShell` 作为最外层 Agent 门面，先用 `GoalRouter` 判断目标意图，再把已支持的库存巡检目标交给现有 `AgentRuntime`。旧命令和旧接口继续保留，新入口 `agent GOAL` 和 `POST /agent/run` 用更接近真实 Agent 的方式调用。

**Tech Stack:** Python, Typer CLI, FastAPI, Pydantic, SQLModel, pytest.

---

### Task 1: Add AgentShell Tests

**Files:**
- Create: `tests/test_agent_shell.py`
- Modify: `tests/test_api.py`
- Modify: `tests/test_cli.py`

- [ ] **Step 1: Write the failing shell tests**

Create `tests/test_agent_shell.py` with tests that expect:

```python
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
```

- [ ] **Step 2: Write the failing API and CLI tests**

Add one API test:

```python
def test_api_agent_run_uses_shell(tmp_path: Path):
    db_path, trace_path = _seed_demo(tmp_path)
    client = TestClient(create_api_app(db_path=db_path, trace_path=trace_path))

    response = client.post("/agent/run", json={"goal": "检查库存并提出补货建议"})

    assert response.status_code == 200
    body = response.json()
    assert body["route"]["intent"] == "inventory_check"
    assert body["run"]["status"] == "waiting_for_approval"
    assert "ACT-RESTOCK-SKU-A" in body["run"]["action_ids"]
```

Add one CLI test:

```python
def test_cli_agent_command_runs_shell(tmp_path):
    db_path = tmp_path / "agent.db"
    trace_path = tmp_path / "agent-trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    result = CliRunner().invoke(
        app,
        [
            "agent",
            "检查库存并提出补货建议",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "Route: inventory_check" in result.stdout
    assert "waiting_for_approval" in result.stdout
    assert "ACT-RESTOCK-SKU-A" in result.stdout
```

- [ ] **Step 3: Run tests and verify RED**

Run:

```powershell
python -m pytest tests/test_agent_shell.py tests/test_api.py::test_api_agent_run_uses_shell tests/test_cli.py::test_cli_agent_command_runs_shell -v --basetemp=.pytest_tmp
```

Expected: tests fail because `ecommerce_ops_agent.agent.shell`, `/agent/run`, and CLI command `agent` do not exist yet.

### Task 2: Implement AgentShell

**Files:**
- Create: `ecommerce_ops_agent/agent/shell.py`
- Modify: `ecommerce_ops_agent/agent/worker.py`

- [ ] **Step 1: Add `GoalRoute`, `GoalRouter`, and `AgentShell`**

Implement:

```python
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
    def __init__(self, db_path: Path, trace_path: Path, router: GoalRouter | None = None) -> None:
        self.db_path = db_path
        self.trace_path = trace_path
        self.router = router or GoalRouter()

    def run(self, goal: str) -> AgentShellResult:
        route = self.router.route(goal)
        if not route.supported:
            raise ValueError(f"暂不支持目标：{goal}。{route.reason}")
        run = AgentRuntime(db_path=self.db_path, trace_path=self.trace_path).start_run(goal=goal)
        return AgentShellResult(goal=goal, route=route, run=run)
```

- [ ] **Step 2: Make Worker trigger through AgentShell**

In `ecommerce_ops_agent/agent/worker.py`, import `AgentShell` and replace direct `self.runtime.start_run(goal=goal)` with:

```python
shell_result = AgentShell(db_path=self.db_path, trace_path=self.trace_path).run(goal=goal)
run = shell_result.run
if run is None:
    raise ValueError("AgentShell 未返回 AgentRun")
```

Keep `self.runtime = AgentRuntime(...)` for backward compatibility with existing tests that use `worker.runtime.approve_run(...)`.

- [ ] **Step 3: Run shell and worker tests**

Run:

```powershell
python -m pytest tests/test_agent_shell.py tests/test_agent_worker.py -v --basetemp=.pytest_tmp
```

Expected: all selected tests pass.

### Task 3: Add Unified API and CLI Entry

**Files:**
- Modify: `ecommerce_ops_agent/api.py`
- Modify: `ecommerce_ops_agent/cli.py`

- [ ] **Step 1: Add API route**

In `api.py`, import `AgentShell`, add request model:

```python
class RunAgentRequest(BaseModel):
    goal: str
```

Add route:

```python
@app.post("/agent/run")
def run_agent(request: RunAgentRequest, _auth: None = Depends(require_auth)) -> dict:
    try:
        return AgentShell(db_path=db_path, trace_path=trace_path).run(request.goal).model_dump()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
```

- [ ] **Step 2: Add CLI command**

In `cli.py`, import `AgentShell` and add:

```python
@app.command("agent")
def agent(
    goal: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        result = AgentShell(db_path=db_path, trace_path=trace_path).run(goal)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    console.print(f"Route: {result.route.intent}")
    console.print(result.route.reason)
    if result.run is not None:
        _print_run(result.run)
```

- [ ] **Step 3: Run API and CLI tests**

Run:

```powershell
python -m pytest tests/test_api.py::test_api_agent_run_uses_shell tests/test_cli.py::test_cli_agent_command_runs_shell -v --basetemp=.pytest_tmp
```

Expected: both tests pass.

### Task 4: Update Chinese Docs

**Files:**
- Modify: `README.md`
- Modify: `docs/architecture-cn.md`
- Modify: `docs/workflow-cn.md`
- Modify: `docs/current-agent-framework-cn.md`
- Modify: `docs/source-code-walkthrough-cn.md`

- [ ] **Step 1: Document the new workflow**

Add `AgentShell` and `GoalRouter` explanations in simple Chinese:

```text
用户目标 -> AgentShell（Agent 统一入口） -> GoalRouter（目标路由器） -> AgentRuntime（库存巡检运行器） -> 等待审批或完成
```

- [ ] **Step 2: Document the test command**

Add:

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli agent "检查库存并提出补货建议"
python -m ecommerce_ops_agent.cli status
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli tasks
```

- [ ] **Step 3: Add source walkthrough section**

Explain `shell.py` in the user-preferred style: what each section does, what `goal`, `route`, `intent`, `supported`, and `run` mean.

### Task 5: Verify and Commit

**Files:**
- All changed source, tests, docs.

- [ ] **Step 1: Run targeted tests**

```powershell
python -m pytest tests/test_agent_shell.py tests/test_api.py::test_api_agent_run_uses_shell tests/test_cli.py::test_cli_agent_command_runs_shell tests/test_agent_worker.py -v --basetemp=.pytest_tmp
```

- [ ] **Step 2: Run full test suite**

```powershell
python -m pytest -v --basetemp=.pytest_tmp
```

- [ ] **Step 3: Check diff formatting and status**

```powershell
git diff --check
git status --short
```

- [ ] **Step 4: Commit locally**

```powershell
git add README.md docs ecommerce_ops_agent tests
git commit -m "Agent v2.0 simple agent shell"
```

Do not push. User will push manually.
