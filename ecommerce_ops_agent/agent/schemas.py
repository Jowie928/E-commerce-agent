from pydantic import BaseModel, Field


class EvidenceRef(BaseModel):
    """一条证据引用。

    source_ref: 证据来源编号，例如 `inventory:SKU-A`。
    summary: 给人看的证据摘要，例如“当前可用库存 20，日均销量 10”。
    """

    source_ref: str
    summary: str


class Alert(BaseModel):
    """告警：Detector（检测器）发现的问题。

    alert_id: 告警编号，例如 `ALERT-STOCK-SKU-A`。
    alert_type: 告警类型，目前主要是库存断货风险。
    severity: 风险等级，目前使用 `high` 或 `medium`。
    target_ref: 告警对象，例如 SKU 编码 `SKU-A`。
    evidence: 这条告警为什么成立的证据列表。
    """

    alert_id: str
    alert_type: str
    severity: str
    target_ref: str
    title: str
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)


class ActionProposal(BaseModel):
    """动作建议：Planner（计划器）根据告警生成的“建议做什么”。

    注意：ActionProposal 只是建议，不会自动执行。
    只有用户运行 approve 命令后，ToolRegistry（工具注册表）才会执行对应工具。
    """

    action_id: str
    action_type: str
    risk_level: str
    target_ref: str
    params: dict = Field(default_factory=dict)
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)
    requires_approval: bool = True


class TickSummary(BaseModel):
    """一次 tick（库存巡检）的统计摘要，用于 CLI 顶部概览。"""

    scanned_skus: int
    alerts: int
    high_risk_alerts: int
    actions: int


class AskResponse(BaseModel):
    """ask 命令返回的结构化回答。

    intent: IntentRouter（意图路由器）识别出的意图，例如 `explain_sku`。
    answer: 给用户看的回答文本。
    sku/action_ids: 回答里引用到的商品或动作编号，方便 CLI、测试和未来前端使用。
    """

    intent: str
    question: str
    answer: str
    sku: str | None = None
    action_ids: list[str] = Field(default_factory=list)
    llm_used: bool = False
    llm_error: str | None = None


class OpsReport(BaseModel):
    """report 命令返回的运营摘要。"""

    scanned_skus: int
    alerts: int
    high_risk_alerts: int
    actions: int
    pending_tasks: int
    action_ids: list[str] = Field(default_factory=list)
    summary: str
    llm_used: bool = False
    llm_error: str | None = None


class ActionDecisionResult(BaseModel):
    """用户对动作建议做出的决策结果，例如 reject。"""

    action_id: str
    outcome: str
    message: str


class OpsTaskView(BaseModel):
    """给 CLI 和测试使用的任务视图。"""

    task_id: str
    task_type: str
    sku: str
    status: str
    suggested_quantity: int | None = None
    supplier_code: str | None = None
    payload: dict = Field(default_factory=dict)


class OpsTaskListResult(BaseModel):
    """tasks 命令返回的任务列表。"""

    tasks: list[OpsTaskView] = Field(default_factory=list)


class OpsTaskMutationResult(BaseModel):
    """complete/cancel 命令返回的任务状态变更结果。"""

    task_id: str
    status: str
    message: str


class InventoryExplanation(BaseModel):
    """explain 命令返回的结构化解释。

    这个对象把“为什么有风险”拆成可检查字段：
    库存、销量、预计断货天数、补货周期、供应缺口、建议动作和审批状态。
    CLI 最后只是把这些字段打印成人能读懂的文本。
    """

    sku: str
    severity: str | None = None
    on_hand: int
    in_transit: int
    available_stock: int
    daily_sales: float
    days_until_stockout: float | None = None
    lead_time_days: int
    risk_gap_days: float | None = None
    recommended_action_id: str | None = None
    suggested_quantity: int | None = None
    target_stock: int | None = None
    raw_restock_quantity: int | None = None
    rounded_restock_quantity: int | None = None
    supplier_code: str | None = None
    supplier_name: str | None = None
    supplier_stock: int | None = None
    min_order_quantity: int | None = None
    supplier_limited: bool = False
    unfilled_quantity: int = 0
    pending_task_id: str | None = None
    pending_task_status: str | None = None
    requires_approval: bool = False
    evidence: list[EvidenceRef] = Field(default_factory=list)
    memory_notes: list[str] = Field(default_factory=list)
    llm_used: bool = False
    llm_error: str | None = None
    explanation: str
