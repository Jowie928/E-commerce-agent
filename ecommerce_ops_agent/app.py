import json
from pathlib import Path

from pydantic import BaseModel
from sqlmodel import select

from ecommerce_ops_agent.agent.explainer import InventoryExplainer
from ecommerce_ops_agent.agent.intent_router import IntentRouter
from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import (
    ActionDecisionResult,
    ActionProposal,
    Alert,
    AskResponse,
    InventoryExplanation,
    OpsTaskListResult,
    OpsTaskMutationResult,
    OpsTaskView,
    OpsReport,
    TickSummary,
)
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import AgentDecision, OpsTask
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy
from ecommerce_ops_agent.llm.client import TextGenerator
from ecommerce_ops_agent.llm.prompts import build_report_prompt, build_sku_explanation_prompt
from ecommerce_ops_agent.memory.store import MemoryStore
from ecommerce_ops_agent.observability.audit import record_audit_event
from ecommerce_ops_agent.observability.trace import TraceLogger
from ecommerce_ops_agent.tools.registry import ToolRegistry, ToolResult


class TickResult(BaseModel):
    alerts: list[Alert]
    actions: list[ActionProposal]
    summary: TickSummary


def run_tick(db_path: Path, trace_path: Path) -> TickResult:
    """运行一次库存巡检。

    参数：
    - db_path: SQLite 数据库文件路径，例如 `data/ecommerce_agent.db`。
    - trace_path: JSONL 运行记录路径，例如 `.traces/latest.jsonl`。

    返回：
    - alerts: 检测器发现的库存风险。
    - actions: 通过安全护栏后的动作建议。
    - summary: 本次巡检的统计摘要。

    这是当前 Agent 的主循环：读取数据、发现风险、生成建议、检查安全护栏。
    这个函数故意不执行任何业务写工具，所以 `tick` 只会提出建议，不会创建任务。
    """
    trace = TraceLogger(trace_path)
    trace.write("tick_started", {"db_path": str(db_path)})

    # 第一步：先把数据库里的零散表数据整理成 InventoryContext（库存上下文）。
    # 后面的检测器、计划器、解释器都只依赖这个上下文，不直接查数据库。
    context = DataGateway(db_path).load_inventory_context()

    # 第二步：检测器只负责判断“有没有问题”，输出 Alert（告警）。
    # 第三步：计划器只负责把告警转成 ActionProposal（动作建议）。
    # alerts 和 actions 都还只是内存里的对象，不会写入 OpsTask。
    alerts = InventoryRiskDetector().detect(context)
    actions = RuleBasedPlanner().plan(alerts, context)
    pending_tasks_by_sku = _load_pending_restock_tasks_by_sku(db_path)

    # 第四步：安全护栏是建议进入用户视野前的安全检查。
    # 不在白名单里的动作会被过滤；高风险动作会被标记为必须人工审批。
    guardrail = GuardrailPolicy()
    # guarded_actions 表示“允许展示给用户、并可等待用户 approve 的动作建议”。
    # 它和原始 actions 的区别是：已经经过白名单和审批要求检查。
    guarded_actions = []
    for action in actions:
        pending_task = pending_tasks_by_sku.get(action.target_ref)
        if pending_task is not None:
            trace.write(
                "action_suppressed_existing_task",
                {
                    "action_id": action.action_id,
                    "sku": action.target_ref,
                    "task_id": pending_task.task_id,
                },
            )
            continue

        decision = guardrail.check(action)
        trace.write(
            "guardrail_checked",
            {
                "action_id": action.action_id,
                "allowed": decision.allowed,
                "requires_approval": decision.requires_approval,
                "reason": decision.reason,
            },
        )
        if decision.allowed:
            # requires_approval 可能被 GuardrailPolicy 强制改成 True。
            # 例如补货动作属于白名单，但仍要求人工确认后才能执行。
            action.requires_approval = decision.requires_approval
            guarded_actions.append(action)

    # summary 只服务于展示和 trace，让用户知道这次巡检扫了多少、发现多少。
    summary = TickSummary(
        scanned_skus=len(context.products),
        alerts=len(alerts),
        high_risk_alerts=sum(1 for alert in alerts if alert.severity == "high"),
        actions=len(guarded_actions),
    )
    trace.write(
        "tick_finished",
        {
            "scanned_skus": summary.scanned_skus,
            "alerts": summary.alerts,
            "high_risk_alerts": summary.high_risk_alerts,
            "actions": summary.actions,
        },
    )
    return TickResult(alerts=alerts, actions=guarded_actions, summary=summary)


def approve_action(
    db_path: Path,
    trace_path: Path,
    action_id: str,
    actor: str = "local-user",
    source: str = "app",
    request_id: str | None = None,
) -> ToolResult:
    """执行一个被用户批准的动作建议。

    参数：
    - action_id: 用户要批准的动作编号，例如 `ACT-RESTOCK-SKU-A`。

    返回：
    - ToolResult.success: 工具是否执行成功。
    - ToolResult.message: 给 CLI 打印的人类可读结果。

    这是当前 Agent 的主要写入口。只有用户明确传入 action_id 后，
    才会通过 ToolRegistry 调用白名单工具并写入 OpsTask。
    """
    trace = TraceLogger(trace_path)

    # 审批时重新跑 tick，而不是复用旧输出。
    # 这样可以避免用户批准的是过期建议，例如库存已经变化但还拿旧动作执行。
    tick_result = run_tick(db_path=db_path, trace_path=trace_path)
    # 从当前最新动作建议里找到用户指定的那一个。
    # 如果没找到，说明这个 action_id 不存在，或当前库存状态下已经不再建议这个动作。
    action = next((item for item in tick_result.actions if item.action_id == action_id), None)
    if action is None:
        return ToolResult(success=False, message=f"未找到 action {action_id}")

    # ToolRegistry 是最后一道执行入口；它只会调用白名单里注册过的工具。
    result = ToolRegistry(db_path).execute(action)
    trace.write(
        "action_approved",
        {
            "action_id": action_id,
            "success": result.success,
            "message": result.message,
        },
    )
    record_audit_event(
        db_path,
        actor=actor,
        source=source,
        action="approve_action",
        target_ref=action_id,
        request_id=request_id,
        detail={"success": result.success, "message": result.message},
    )
    return result


def explain_sku(
    db_path: Path,
    trace_path: Path,
    sku: str,
    memory_dir: Path = Path("memory"),
    llm_client: TextGenerator | None = None,
) -> InventoryExplanation:
    """解释一个 SKU 为什么有风险。

    参数：
    - sku: 商品编码，例如 `SKU-A`。

    返回：
    - InventoryExplanation: 包含库存、销量、断货天数、补货周期、供应缺口等字段。

    explain 只读数据并写 trace，不会调用工具、不创建任务。
    它的作用是把库存、销量、补货周期、供应缺口这些证据整理成人能看懂的话。
    """
    trace = TraceLogger(trace_path)
    context = DataGateway(db_path).load_inventory_context()
    sku_memory_note = MemoryStore(memory_dir).get_sku_note(sku)
    pending_task = _load_pending_restock_tasks_by_sku(db_path).get(sku)
    # InventoryExplainer 复用 detector/planner/guardrail 的结果，避免解释和 tick 判断不一致。
    explanation = InventoryExplainer().explain(
        context,
        sku,
        sku_memory_note=sku_memory_note,
        pending_task_id=pending_task.task_id if pending_task else None,
        pending_task_status=pending_task.status if pending_task else None,
    )
    if llm_client is not None:
        explanation = _polish_explanation_with_llm(explanation, llm_client)
    trace.write(
        "sku_explained",
        {
            "sku": sku,
            "severity": explanation.severity,
            "recommended_action_id": explanation.recommended_action_id,
            "memory_notes": len(explanation.memory_notes),
            "llm_used": explanation.llm_used,
            "llm_error": explanation.llm_error,
        },
    )
    return explanation


def answer_question(
    db_path: Path,
    trace_path: Path,
    question: str,
    memory_dir: Path = Path("memory"),
    llm_client: TextGenerator | None = None,
) -> AskResponse:
    """回答用户的简单自然语言问题。

    当前版本用 IntentRouter（规则意图路由器）把问题分发到已有能力，
    不调用 LLM，也不执行写工具。
    """
    trace = TraceLogger(trace_path)
    routed = IntentRouter().route(question)
    action_ids: list[str] = []

    if routed.intent == "explain_sku" and routed.sku is not None:
        explanation = explain_sku(
            db_path=db_path,
            trace_path=trace_path,
            sku=routed.sku,
            memory_dir=memory_dir,
            llm_client=llm_client,
        )
        answer = explanation.explanation
        if explanation.recommended_action_id:
            action_ids.append(explanation.recommended_action_id)
        llm_used = explanation.llm_used
        llm_error = explanation.llm_error
    elif routed.intent == "report":
        report = generate_report(
            db_path=db_path,
            trace_path=trace_path,
            llm_client=llm_client,
        )
        answer = report.summary
        action_ids = report.action_ids
        llm_used = report.llm_used
        llm_error = report.llm_error
    elif routed.intent in {"inventory_risks", "action_proposals"}:
        llm_used = False
        llm_error = None
        tick_result = run_tick(db_path=db_path, trace_path=trace_path)
        action_ids = [action.action_id for action in tick_result.actions]
        if routed.intent == "inventory_risks":
            if tick_result.alerts:
                alert_lines = [
                    f"{alert.target_ref}: {alert.severity}，{alert.reason}"
                    for alert in tick_result.alerts
                ]
                answer = "当前库存风险：" + "；".join(alert_lines)
            else:
                answer = "当前没有发现库存风险。"
        elif tick_result.actions:
            action_lines = [
                _format_action_summary(action)
                for action in tick_result.actions
            ]
            answer = "当前动作建议：" + "；".join(action_lines)
        else:
            answer = "当前没有生成动作建议。"
    else:
        llm_used = False
        llm_error = None
        answer = "当前 ask 只支持库存风险、SKU 解释、动作建议和运营报告类问题。"

    trace.write(
        "question_answered",
        {
            "intent": routed.intent,
            "sku": routed.sku,
            "action_ids": action_ids,
            "llm_used": llm_used,
            "llm_error": llm_error,
        },
    )
    return AskResponse(
        intent=routed.intent,
        question=question,
        answer=answer,
        sku=routed.sku,
        action_ids=action_ids,
        llm_used=llm_used,
        llm_error=llm_error,
    )


def generate_report(
    db_path: Path,
    trace_path: Path,
    llm_client: TextGenerator | None = None,
) -> OpsReport:
    """生成一次运营摘要。

    report 复用 tick 的巡检结果，并补充当前待处理 OpsTask 数量。
    """
    trace = TraceLogger(trace_path)
    tick_result = run_tick(db_path=db_path, trace_path=trace_path)
    with get_session(db_path) as session:
        pending_tasks = session.exec(
            select(OpsTask).where(OpsTask.status == "pending")
        ).all()

    action_ids = [action.action_id for action in tick_result.actions]
    action_text = (
        "；".join(_format_action_summary(action) for action in tick_result.actions)
        if tick_result.actions
        else "无"
    )
    summary = (
        f"本次扫描 {tick_result.summary.scanned_skus} 个 SKU，"
        f"发现 {tick_result.summary.alerts} 条告警，其中高风险 "
        f"{tick_result.summary.high_risk_alerts} 个。"
        f"建议动作 {tick_result.summary.actions} 个：{action_text}。"
        f"当前待处理任务 {len(pending_tasks)} 个。"
    )
    report = OpsReport(
        scanned_skus=tick_result.summary.scanned_skus,
        alerts=tick_result.summary.alerts,
        high_risk_alerts=tick_result.summary.high_risk_alerts,
        actions=tick_result.summary.actions,
        pending_tasks=len(pending_tasks),
        action_ids=action_ids,
        summary=summary,
    )
    if llm_client is not None:
        report = _polish_report_with_llm(report, llm_client)
    trace.write(
        "report_generated",
        {
            "alerts": report.alerts,
            "actions": report.actions,
            "pending_tasks": report.pending_tasks,
            "llm_used": report.llm_used,
            "llm_error": report.llm_error,
        },
    )
    return report


def reject_action(
    db_path: Path,
    trace_path: Path,
    action_id: str,
    reason: str = "用户拒绝",
    actor: str = "local-user",
    source: str = "app",
    request_id: str | None = None,
) -> ActionDecisionResult:
    """记录用户拒绝某个动作建议。

    reject 不执行工具，但会写 AgentDecision 和 trace，便于后续复盘。
    """
    trace = TraceLogger(trace_path)
    with get_session(db_path) as session:
        session.add(
            AgentDecision(
                run_id=trace_path.stem,
                decision_type="action_rejected",
                target_ref=action_id,
                outcome="rejected",
                reason=reason,
            )
        )
        session.commit()

    trace.write(
        "action_rejected",
        {
            "action_id": action_id,
            "reason": reason,
        },
    )
    record_audit_event(
        db_path,
        actor=actor,
        source=source,
        action="reject_action",
        target_ref=action_id,
        request_id=request_id,
        detail={"reason": reason},
    )
    return ActionDecisionResult(
        action_id=action_id,
        outcome="rejected",
        message=f"已拒绝动作 {action_id}：{reason}",
    )


def list_tasks(db_path: Path, status: str | None = None) -> OpsTaskListResult:
    """列出本地运营任务。"""
    with get_session(db_path) as session:
        statement = select(OpsTask)
        if status is not None:
            statement = statement.where(OpsTask.status == status)
        tasks = session.exec(statement).all()

    return OpsTaskListResult(tasks=[_task_to_view(task) for task in tasks])


def complete_task(
    db_path: Path,
    trace_path: Path,
    task_id: str,
    actual_quantity: int,
    note: str = "用户标记完成",
    actor: str = "local-user",
    source: str = "app",
    request_id: str | None = None,
) -> OpsTaskMutationResult:
    """把一个 OpsTask 标记为 completed，并记录实际处理结果。"""
    trace = TraceLogger(trace_path)
    with get_session(db_path) as session:
        task = session.exec(select(OpsTask).where(OpsTask.task_id == task_id)).first()
        if task is None:
            raise ValueError(f"未找到任务 {task_id}")

        payload = _load_task_payload(task)
        payload["actual_quantity"] = actual_quantity
        payload["completion_note"] = note
        task.status = "completed"
        task.payload_json = json.dumps(payload, ensure_ascii=False)
        session.add(
            AgentDecision(
                run_id=trace_path.stem,
                decision_type="task_completed",
                target_ref=task_id,
                outcome="completed",
                reason=note,
            )
        )
        session.add(task)
        session.commit()

    trace.write(
        "task_completed",
        {
            "task_id": task_id,
            "actual_quantity": actual_quantity,
            "note": note,
        },
    )
    record_audit_event(
        db_path,
        actor=actor,
        source=source,
        action="complete_task",
        target_ref=task_id,
        request_id=request_id,
        detail={"actual_quantity": actual_quantity, "note": note},
    )
    return OpsTaskMutationResult(
        task_id=task_id,
        status="completed",
        message=f"已完成任务 {task_id}",
    )


def cancel_task(
    db_path: Path,
    trace_path: Path,
    task_id: str,
    reason: str,
    actor: str = "local-user",
    source: str = "app",
    request_id: str | None = None,
) -> OpsTaskMutationResult:
    """把一个 OpsTask 标记为 cancelled，并记录取消原因。"""
    trace = TraceLogger(trace_path)
    with get_session(db_path) as session:
        task = session.exec(select(OpsTask).where(OpsTask.task_id == task_id)).first()
        if task is None:
            raise ValueError(f"未找到任务 {task_id}")

        payload = _load_task_payload(task)
        payload["cancel_reason"] = reason
        task.status = "cancelled"
        task.payload_json = json.dumps(payload, ensure_ascii=False)
        session.add(
            AgentDecision(
                run_id=trace_path.stem,
                decision_type="task_cancelled",
                target_ref=task_id,
                outcome="cancelled",
                reason=reason,
            )
        )
        session.add(task)
        session.commit()

    trace.write(
        "task_cancelled",
        {
            "task_id": task_id,
            "reason": reason,
        },
    )
    record_audit_event(
        db_path,
        actor=actor,
        source=source,
        action="cancel_task",
        target_ref=task_id,
        request_id=request_id,
        detail={"reason": reason},
    )
    return OpsTaskMutationResult(
        task_id=task_id,
        status="cancelled",
        message=f"已取消任务 {task_id}",
    )


def _polish_explanation_with_llm(
    explanation: InventoryExplanation,
    llm_client: TextGenerator,
) -> InventoryExplanation:
    try:
        text = llm_client.generate_text(
            purpose="sku_explanation",
            prompt=build_sku_explanation_prompt(explanation),
        )
    except Exception as exc:
        return explanation.model_copy(
            update={
                "llm_used": False,
                "llm_error": str(exc),
            }
        )
    return explanation.model_copy(
        update={
            "explanation": text,
            "llm_used": True,
            "llm_error": None,
        }
    )


def _load_pending_restock_tasks_by_sku(db_path: Path) -> dict[str, OpsTask]:
    with get_session(db_path) as session:
        tasks = session.exec(
            select(OpsTask).where(
                OpsTask.task_type == "restock",
                OpsTask.status == "pending",
            )
        ).all()
    return {task.sku: task for task in tasks}


def _load_task_payload(task: OpsTask) -> dict:
    return json.loads(task.payload_json or "{}")


def _task_to_view(task: OpsTask) -> OpsTaskView:
    payload = _load_task_payload(task)
    return OpsTaskView(
        task_id=task.task_id,
        task_type=task.task_type,
        sku=task.sku,
        status=task.status,
        suggested_quantity=payload.get("suggested_quantity"),
        supplier_code=payload.get("supplier_code"),
        payload=payload,
    )


def _format_action_summary(action: ActionProposal) -> str:
    supplier_code = action.params.get("supplier_code")
    suggested_quantity = action.params.get("suggested_quantity")
    unfilled_quantity = action.params.get("unfilled_quantity", 0)
    if supplier_code and suggested_quantity is not None:
        shortage_text = f"，仍缺 {unfilled_quantity} 件" if unfilled_quantity else ""
        return (
            f"{action.action_id}: {action.target_ref} 向 {supplier_code} "
            f"补货 {suggested_quantity} 件{shortage_text}，需要审批"
        )
    return (
        f"{action.action_id}: {action.action_type}，目标 {action.target_ref}，需要审批"
    )


def _polish_report_with_llm(report: OpsReport, llm_client: TextGenerator) -> OpsReport:
    try:
        text = llm_client.generate_text(
            purpose="ops_report",
            prompt=build_report_prompt(report),
        )
    except Exception as exc:
        return report.model_copy(
            update={
                "llm_used": False,
                "llm_error": str(exc),
            }
        )
    return report.model_copy(
        update={
            "summary": text,
            "llm_used": True,
            "llm_error": None,
        }
    )
