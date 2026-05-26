from pydantic import BaseModel, Field


class EvidenceRef(BaseModel):
    source_ref: str
    summary: str


class Alert(BaseModel):
    alert_id: str
    alert_type: str
    severity: str
    target_ref: str
    title: str
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)


class ActionProposal(BaseModel):
    action_id: str
    action_type: str
    risk_level: str
    target_ref: str
    params: dict = Field(default_factory=dict)
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)
    requires_approval: bool = True


class TickSummary(BaseModel):
    scanned_skus: int
    alerts: int
    high_risk_alerts: int
    actions: int


class InventoryExplanation(BaseModel):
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
    requires_approval: bool = False
    evidence: list[EvidenceRef] = Field(default_factory=list)
    explanation: str
