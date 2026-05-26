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
