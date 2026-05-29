from datetime import UTC, datetime
from typing import Optional

from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Organization(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str


class Store(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: int = Field(index=True)
    platform: str = Field(index=True)
    name: str


class Product(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: int = Field(default=1, index=True)
    sku: str = Field(index=True, unique=True)
    name: str
    daily_sales: float = 0
    is_priority: bool = False
    gross_margin: float = 0
    created_at: datetime = Field(default_factory=utc_now)


class InventoryNode(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    node_id: str = Field(index=True, unique=True)
    name: str
    node_type: str
    platform: str = "internal"


class InventorySnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    sku: str = Field(index=True)
    node_id: str = Field(index=True)
    on_hand: int = 0
    in_transit: int = 0
    reserved: int = 0
    updated_at: datetime = Field(default_factory=utc_now)


class ReorderPolicy(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: int = Field(default=1, index=True)
    safety_stock_days: int = 7
    reorder_cycle_days: int = 30
    prep_days: int = 2
    high_risk_days: int = 5
    medium_risk_days: int = 10


class TransitRule(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    from_node_id: str = Field(index=True)
    to_node_id: str = Field(index=True)
    transit_type: str
    standard_days: int


class Supplier(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    supplier_code: str = Field(index=True, unique=True)
    name: str
    default_lead_time_days: int = 7
    reliability_score: float = 0.8


class SupplierProduct(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    supplier_code: str = Field(index=True)
    sku: str = Field(index=True)
    supplier_stock: int = 0
    cost_price: float = 0
    min_order_quantity: int = 1
    updated_at: datetime = Field(default_factory=utc_now)


class OpsTask(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: str = Field(index=True, unique=True)
    task_type: str
    sku: str = Field(index=True)
    status: str = "pending"
    payload_json: str
    source_ref: str
    created_at: datetime = Field(default_factory=utc_now)


class AgentRunRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: str = Field(index=True, unique=True)
    goal: str
    status: str = Field(index=True)
    result_json: str = "{}"
    created_at: datetime = Field(default_factory=utc_now)


class AgentRunStepRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: str = Field(index=True)
    step_name: str
    status: str
    summary: str = ""
    payload_json: str = "{}"
    created_at: datetime = Field(default_factory=utc_now)


class AgentDecision(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: str = Field(index=True)
    decision_type: str
    target_ref: str = Field(index=True)
    outcome: str
    reason: str
    created_at: datetime = Field(default_factory=utc_now)


class WorkerJobRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    job_id: str = Field(index=True, unique=True)
    trigger_type: str = Field(index=True)
    status: str = Field(index=True)
    run_id: str | None = Field(default=None, index=True)
    skipped_reason: str | None = None
    error_message: str | None = None
    retry_count: int = 0
    max_retries: int = 0
    retry_of_job_id: str | None = Field(default=None, index=True)
    started_at: datetime = Field(default_factory=utc_now)
    finished_at: datetime | None = None


class WorkerLockRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    lock_name: str = Field(index=True, unique=True)
    owner: str
    acquired_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime


class AgentScheduleRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    schedule_id: str = Field(default="default", index=True, unique=True)
    enabled: bool = Field(default=False, index=True)
    interval_seconds: int = 300
    goal: str
    next_run_at: datetime | None = Field(default=None, index=True)
    last_run_at: datetime | None = None
    updated_at: datetime = Field(default_factory=utc_now)


class AuditLogRecord(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    event_id: str = Field(index=True, unique=True)
    actor: str = Field(index=True)
    source: str = Field(index=True)
    action: str = Field(index=True)
    target_ref: str = Field(index=True)
    run_id: str | None = Field(default=None, index=True)
    request_id: str | None = Field(default=None, index=True)
    detail_json: str = "{}"
    created_at: datetime = Field(default_factory=utc_now)
