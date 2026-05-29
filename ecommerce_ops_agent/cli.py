from pathlib import Path
from threading import Thread
from time import sleep

import typer
from rich.console import Console
from rich.table import Table
from sqlmodel import select

from ecommerce_ops_agent.agent.inbox import get_agent_inbox
from ecommerce_ops_agent.agent.runtime import AgentRuntime
from ecommerce_ops_agent.agent.scheduler import AgentScheduler
from ecommerce_ops_agent.agent.shell import AgentShell
from ecommerce_ops_agent.agent.worker import AgentWorker
from ecommerce_ops_agent.api import create_api_app
from ecommerce_ops_agent.app import (
    answer_question,
    approve_action,
    cancel_task,
    complete_task,
    explain_sku,
    generate_report,
    list_tasks,
    reject_action,
    run_tick,
)
from ecommerce_ops_agent.config import AgentConfig, load_agent_config
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import AgentRunRecord
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.evals.runner import run_evals
from ecommerce_ops_agent.llm.client import LLMConfig, OpenAIResponsesClient, TextGenerator
from ecommerce_ops_agent.observability.metrics import summarize_trace

app = typer.Typer(help="E-commerce Ops Agent CLI")
console = Console()
DEFAULT_CONFIG_PATH = Path("config/agent.yaml")
DEFAULT_LOCAL_CONFIG_PATH = Path("config/agent.local.yaml")


def _load_config(config_path: Path, local_config_path: Path) -> AgentConfig:
    return load_agent_config(config_path=config_path, local_config_path=local_config_path)


def _build_llm_client(
    config: AgentConfig,
    enabled: bool | None,
    model: str | None,
) -> TextGenerator | None:
    """根据配置文件、环境变量和 CLI 参数创建可选 LLM 客户端。"""
    enabled = config.llm.enabled if enabled is None else enabled
    if not enabled:
        return None
    llm_config = LLMConfig(
        enabled=True,
        api_key=config.llm.api_key,
        model=model or config.llm.model,
        base_url=config.llm.base_url,
        timeout_seconds=config.llm.timeout_seconds,
    )
    if not llm_config.is_configured:
        raise typer.BadParameter("启用 LLM 需要设置 OPENAI_API_KEY，并设置 OPENAI_MODEL 或传入 --llm-model。")
    return OpenAIResponsesClient(llm_config)


def _latest_run_id(db_path: Path, status: str | None = None) -> str:
    with get_session(db_path) as session:
        statement = select(AgentRunRecord)
        if status is not None:
            statement = statement.where(AgentRunRecord.status == status)
        runs = session.exec(statement).all()
    if not runs:
        label = f"状态为 {status} 的 AgentRun" if status else "AgentRun"
        raise ValueError(f"未找到{label}。请先运行 demo 或 run-goal。")
    latest = max(runs, key=lambda run: (run.created_at, run.id or 0))
    return latest.run_id


def _run_api_server(api_app, host: str, port: int) -> None:
    try:
        import uvicorn
    except ImportError as exc:
        raise typer.BadParameter("启动 API server 需要安装 uvicorn。") from exc
    uvicorn.run(api_app, host=host, port=port)


def _start_scheduler_thread(
    *,
    db_path: Path,
    trace_path: Path,
    interval_seconds: int,
    goal: str,
) -> Thread:
    scheduler = AgentScheduler(
        db_path=db_path,
        trace_path=trace_path,
        default_interval_seconds=interval_seconds,
        default_goal=goal,
    )
    scheduler.resume()
    thread = Thread(
        target=scheduler.run_loop,
        kwargs={"poll_seconds": min(interval_seconds, 5)},
        daemon=True,
    )
    thread.start()
    return thread


@app.callback()
def main() -> None:
    # Typer（命令行库）在只有一个命令时会把 app（命令应用）折叠成“单命令模式”。
    # 保留空 callback（命令组回调）可以固定为“命令组模式”，避免 `version` 这类子命令失效。
    pass


@app.command()
def version() -> None:
    typer.echo("E-commerce Ops Agent v0.1.0")


@app.command()
def seed(
    db_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """生成本地 demo 数据；第一次试用前先跑这个命令。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    seed_demo_data(db_path)
    typer.echo(f"Seeded demo data into {db_path}")


@app.command()
def demo(
    goal: str = "检查库存并提出补货建议",
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """一键准备 demo 数据，并创建一次等待审批的 AgentRun。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    seed_demo_data(db_path)
    console.print(f"Demo data ready: {db_path}")
    run = AgentRuntime(db_path=db_path, trace_path=trace_path).start_run(goal=goal)
    _print_run(run)
    if run.status == "waiting_for_approval" and run.action_ids:
        console.print("Next: python -m ecommerce_ops_agent.cli approve-latest")


@app.command("agent")
def agent(
    goal: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """把自然语言目标交给 Agent，由 Agent 选择当前支持的执行链路。"""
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


@app.command()
def tick(
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """巡检库存风险，只展示告警和建议，不执行补货工具。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    # CLI 只负责把 app.py 返回的结构化结果打印出来。
    # 真正的业务顺序在 run_tick 里：读数据 -> 检测 -> 计划 -> 安全检查。
    result = run_tick(db_path=db_path, trace_path=trace_path)
    console.print(
        f"Scanned {result.summary.scanned_skus} SKU(s), "
        f"found {result.summary.alerts} alert(s), "
        f"{result.summary.high_risk_alerts} high risk, "
        f"generated {result.summary.actions} action proposal(s)."
    )
    table = Table(title="Inventory Risk Alerts")
    table.add_column("Alert")
    table.add_column("Severity")
    table.add_column("SKU")
    table.add_column("Reason")
    for alert in result.alerts:
        # 每一行是一条 Alert（告警）：哪个 SKU 有风险、风险等级、原因是什么。
        table.add_row(alert.alert_id, alert.severity, alert.target_ref, alert.reason)
    console.print(table)
    console.print(f"Generated {len(result.actions)} action proposal(s).")

    if result.actions:
        action_table = Table(title="Action Proposals")
        action_table.add_column("Action")
        action_table.add_column("SKU")
        action_table.add_column("Qty")
        action_table.add_column("Supplier")
        action_table.add_column("Gap")
        action_table.add_column("Approval")
        for action in result.actions:
            # 每一行是一条 ActionProposal（动作建议）。
            # 这里显示的是“建议”，不是已经执行的任务。
            quantity = action.params.get("suggested_quantity", "")
            supplier = action.params.get("supplier_code") or ""
            gap = action.params.get("unfilled_quantity", "")
            action_table.add_row(
                action.action_id,
                action.target_ref,
                str(quantity),
                str(supplier),
                str(gap),
                "required" if action.requires_approval else "not required",
            )
        console.print(action_table)


@app.command()
def status(
    run_id: str | None = typer.Argument(None),
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """查看指定 AgentRun；不传 run_id 时查看最近一次运行。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        run_id = run_id or _latest_run_id(db_path)
        run = AgentRuntime(db_path=db_path, trace_path=trace_path).get_run(run_id)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _print_run(run)


@app.command()
def events(
    run_id: str | None = typer.Argument(None),
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """查看指定 AgentRun 的运行事件；不传 run_id 时查看最近一次运行。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        run_id = run_id or _latest_run_id(db_path)
        run_events = AgentRuntime(db_path=db_path, trace_path=trace_path).get_events(run_id)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    table = Table(title=f"Run Events: {run_id}")
    table.add_column("Event")
    table.add_column("Status")
    table.add_column("Summary")
    for event in run_events:
        table.add_row(event.event_type, event.status, event.summary)
    console.print(table)


@app.command("approve-latest")
def approve_latest(
    run_id: str | None = typer.Argument(None),
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """批准最近一次等待审批的 AgentRun 的第一个动作。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    runtime = AgentRuntime(db_path=db_path, trace_path=trace_path)
    try:
        run_id = run_id or _latest_run_id(db_path, status="waiting_for_approval")
        run = runtime.get_run(run_id)
        if not run.action_ids:
            raise ValueError(f"运行 {run_id} 没有可审批动作。")
        approved = runtime.approve_run(
            run_id=run_id,
            action_id=run.action_ids[0],
            actor="local-user",
            source="cli",
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _print_run(approved)


@app.command()
def serve(
    host: str = "127.0.0.1",
    port: int = 8000,
    with_worker: bool = False,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """启动本地 FastAPI server，供前端或其他服务调用。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    api_app = create_api_app(
        db_path=db_path,
        trace_path=trace_path,
        api_token=config.security.api_token,
    )
    if with_worker:
        _start_scheduler_thread(
            db_path=db_path,
            trace_path=trace_path,
            interval_seconds=config.worker.interval_seconds,
            goal=config.worker.goal,
        )
        console.print("Worker scheduler started")
    console.print(f"Serving API on http://{host}:{port}")
    _run_api_server(api_app, host=host, port=port)


@app.command()
def trigger(
    force: bool = False,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """手动触发一次后台检查；有待审批 Run 时默认跳过，避免重复建议。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    result = AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once(
        goal=config.worker.goal,
        force=force,
    )
    _print_trigger_result(result)


@app.command()
def inbox(
    db_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """查看当前需要人工处理的 AgentRun 和本地任务。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    _print_inbox(get_agent_inbox(db_path))


@app.command()
def worker(
    interval_seconds: int | None = None,
    max_cycles: int | None = None,
    force: bool = False,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """启动后台工作器，按间隔自动触发检查；本地试用可传 --max-cycles。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    interval_seconds = interval_seconds or config.worker.interval_seconds
    agent_worker = AgentWorker(db_path=db_path, trace_path=trace_path)
    cycles = 0
    console.print(f"Worker started. interval={interval_seconds}s")
    while max_cycles is None or cycles < max_cycles:
        result = agent_worker.trigger_once(goal=config.worker.goal, force=force)
        _print_trigger_result(result)
        cycles += 1
        if max_cycles is not None and cycles >= max_cycles:
            break
        sleep(interval_seconds)


@app.command("retry-job")
def retry_job(
    job_id: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """重试一个 failed worker job，并创建新的 retry job 记录。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        result = AgentWorker(db_path=db_path, trace_path=trace_path).retry_failed_job(
            job_id,
            goal=config.worker.goal,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _print_trigger_result(result)


@app.command()
def approve(
    action_id: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """用户明确批准某个 action_id（动作编号）后，才真正执行对应工具。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    # approve 是当前 CLI 里唯一会触发补货任务写入的命令。
    result = approve_action(
        db_path=db_path,
        trace_path=trace_path,
        action_id=action_id,
        actor="local-user",
        source="cli",
    )
    console.print(result.message)


@app.command()
def reject(
    action_id: str,
    reason: str = "用户拒绝",
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """拒绝某个动作建议，并写入 trace（运行记录）和 AgentDecision（决策历史）。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    result = reject_action(
        db_path=db_path,
        trace_path=trace_path,
        action_id=action_id,
        reason=reason,
        actor="local-user",
        source="cli",
    )
    console.print(result.message)


@app.command()
def tasks(
    status: str | None = None,
    db_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """查看本地 OpsTask（运营任务）列表。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    result = list_tasks(db_path=db_path, status=status)
    table = Table(title="Ops Tasks")
    table.add_column("Task")
    table.add_column("Type")
    table.add_column("SKU")
    table.add_column("Status")
    table.add_column("Qty")
    table.add_column("Supplier")
    for task in result.tasks:
        table.add_row(
            task.task_id,
            task.task_type,
            task.sku,
            task.status,
            str(task.suggested_quantity or ""),
            task.supplier_code or "",
        )
    console.print(table)


@app.command()
def complete(
    task_id: str,
    actual_quantity: int = typer.Option(...),
    note: str = "用户标记完成",
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """把一个 OpsTask（运营任务）标记为完成。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        result = complete_task(
            db_path=db_path,
            trace_path=trace_path,
            task_id=task_id,
            actual_quantity=actual_quantity,
            note=note,
            actor="local-user",
            source="cli",
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    console.print(result.message)


@app.command()
def cancel(
    task_id: str,
    reason: str = typer.Option(...),
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """取消一个 OpsTask（运营任务），并记录原因。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        result = cancel_task(
            db_path=db_path,
            trace_path=trace_path,
            task_id=task_id,
            reason=reason,
            actor="local-user",
            source="cli",
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    console.print(result.message)


@app.command("run-goal")
def run_goal(
    goal: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """创建一次 AgentRun（Agent 运行），并自动推进到完成或等待审批。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    run = AgentRuntime(db_path=db_path, trace_path=trace_path).start_run(goal=goal)
    _print_run(run)


@app.command("run-status")
def run_status(
    run_id: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """查看一次 AgentRun 的状态和步骤。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        run = AgentRuntime(db_path=db_path, trace_path=trace_path).get_run(run_id)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _print_run(run)


@app.command("run-approve")
def run_approve(
    run_id: str,
    action_id: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """批准某次 AgentRun 中等待审批的动作，并恢复执行。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    try:
        run = AgentRuntime(db_path=db_path, trace_path=trace_path).approve_run(
            run_id=run_id,
            action_id=action_id,
            actor="local-user",
            source="cli",
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    _print_run(run)


@app.command()
def ask(
    question: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    memory_dir: Path | None = None,
    llm: bool | None = None,
    llm_model: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """用简单自然语言询问库存风险、SKU 解释、动作建议或运营报告。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    memory_dir = memory_dir or config.memory.path
    llm_client = _build_llm_client(config, llm, llm_model)
    response = answer_question(
        db_path=db_path,
        trace_path=trace_path,
        question=question,
        memory_dir=memory_dir,
        llm_client=llm_client,
    )
    console.print(f"意图: {response.intent}")
    if response.sku:
        console.print(f"SKU: {response.sku}")
    if response.action_ids:
        console.print(f"相关动作: {', '.join(response.action_ids)}")
    if response.llm_used:
        console.print("LLM: 已启用")
    elif response.llm_error:
        console.print(f"LLM: 调用失败，已回退规则版。原因：{response.llm_error}")
    console.print(response.answer, soft_wrap=True)


@app.command()
def report(
    db_path: Path | None = None,
    trace_path: Path | None = None,
    llm: bool | None = None,
    llm_model: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """生成当前库存风险和动作建议的运营摘要。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    llm_client = _build_llm_client(config, llm, llm_model)
    result = generate_report(
        db_path=db_path,
        trace_path=trace_path,
        llm_client=llm_client,
    )
    if result.llm_used:
        console.print("LLM: 已启用")
    elif result.llm_error:
        console.print(f"LLM: 调用失败，已回退规则版。原因：{result.llm_error}")
    console.print(result.summary)


@app.command()
def explain(
    sku: str,
    db_path: Path | None = None,
    trace_path: Path | None = None,
    memory_dir: Path | None = None,
    llm: bool | None = None,
    llm_model: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """解释一个 SKU 的风险证据；只读数据，不创建任务。"""
    config = _load_config(config_path, local_config_path)
    db_path = db_path or config.database.path
    trace_path = trace_path or config.trace.path
    memory_dir = memory_dir or config.memory.path
    llm_client = _build_llm_client(config, llm, llm_model)
    try:
        explanation = explain_sku(
            db_path=db_path,
            trace_path=trace_path,
            sku=sku,
            memory_dir=memory_dir,
            llm_client=llm_client,
        )
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    # explanation 是结构化对象；下面只是把它的字段逐项打印成人能读懂的格式。
    severity = "高风险" if explanation.severity == "high" else "风险"
    console.print(f"{explanation.sku} 是{severity}库存项。")
    console.print(f"当前可用库存: {explanation.available_stock}")
    console.print(f"平台仓库存: {explanation.on_hand}")
    console.print(f"在途库存: {explanation.in_transit}")
    console.print(f"日均销量: {explanation.daily_sales:g}")
    if explanation.days_until_stockout is not None:
        console.print(f"预计断货时间: {explanation.days_until_stockout:.1f} 天")
    console.print(f"补货预计需要: {explanation.lead_time_days} 天")
    if explanation.risk_gap_days is not None:
        console.print(f"供应缺口: {explanation.risk_gap_days:.1f} 天")
    if explanation.recommended_action_id:
        console.print(f"建议动作: {explanation.recommended_action_id}")
        if explanation.suggested_quantity is not None:
            console.print(f"建议补货量: {explanation.suggested_quantity}")
        if explanation.target_stock is not None:
            console.print(f"目标库存: {explanation.target_stock}")
        if explanation.supplier_code:
            console.print(f"建议供应商: {explanation.supplier_code}（{explanation.supplier_name}）")
        if explanation.supplier_limited:
            console.print(f"供应商库存不足: 仍缺 {explanation.unfilled_quantity} 件")
        console.print(f"需要审批: {'是' if explanation.requires_approval else '否'}")
    if explanation.pending_task_id:
        console.print(f"已有待处理任务: {explanation.pending_task_id}")
    if explanation.memory_notes:
        console.print(f"业务记忆: {'；'.join(explanation.memory_notes)}")
    if explanation.llm_used:
        console.print("LLM: 已启用")
    elif explanation.llm_error:
        console.print(f"LLM: 调用失败，已回退规则版。原因：{explanation.llm_error}")
    console.print(explanation.explanation)


@app.command()
def eval(work_dir: Path = Path(".eval-runs")) -> None:
    """运行固定评测，确认巡检、建议和解释链路仍符合预期。"""
    result = run_evals(work_dir)
    console.print(f"Eval: {result.passed}/{result.total} passed, {result.failed} failed")


@app.command("trace-summary")
def trace_summary(
    trace_path: Path | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    local_config_path: Path = DEFAULT_LOCAL_CONFIG_PATH,
) -> None:
    """汇总 trace（运行记录），帮助回看 Agent（助理程序）跑过哪些步骤。"""
    config = _load_config(config_path, local_config_path)
    trace_path = trace_path or config.trace.path
    summary = summarize_trace(trace_path)
    console.print(summary)


def _print_run(run) -> None:
    console.print(f"Run: {run.run_id}")
    console.print(f"Goal: {run.goal}")
    console.print(f"Status: {run.status}")
    if run.action_ids:
        console.print(f"Actions: {', '.join(run.action_ids)}")
    if run.approved_action_id:
        console.print(f"Approved action: {run.approved_action_id}")
    table = Table(title="Run Steps")
    table.add_column("Step")
    table.add_column("Status")
    table.add_column("Summary")
    for step in run.steps:
        table.add_row(step.step_name, step.status, step.summary)
    console.print(table)


def _print_trigger_result(result) -> None:
    if result.skipped:
        console.print(result.reason)
        if result.existing_waiting_run_ids:
            console.print(f"Existing runs: {', '.join(result.existing_waiting_run_ids)}")
        return
    if result.run is not None:
        _print_run(result.run)


def _print_inbox(inbox_view) -> None:
    console.print(
        "Inbox: "
        f"{inbox_view.waiting_runs_count} waiting run(s), "
        f"{inbox_view.waiting_actions_count} waiting action(s), "
        f"{inbox_view.pending_tasks_count} pending task(s)."
    )
    waiting_action_ids = [
        action_id
        for run in inbox_view.waiting_runs
        for action_id in run.action_ids
    ]
    if waiting_action_ids:
        console.print(f"Waiting actions: {', '.join(waiting_action_ids)}")

    run_table = Table(title="Waiting AgentRuns")
    run_table.add_column("Run")
    run_table.add_column("Status")
    run_table.add_column("Actions")
    run_table.add_column("Goal")
    for run in inbox_view.waiting_runs:
        run_table.add_row(
            run.run_id,
            run.status,
            ", ".join(run.action_ids),
            run.goal,
        )
    console.print(run_table)

    task_table = Table(title="Pending OpsTasks")
    task_table.add_column("Task")
    task_table.add_column("SKU")
    task_table.add_column("Qty")
    task_table.add_column("Supplier")
    for task in inbox_view.pending_tasks:
        task_table.add_row(
            task.task_id,
            task.sku,
            str(task.suggested_quantity or ""),
            task.supplier_code or "",
        )
    console.print(task_table)


if __name__ == "__main__":
    app()
