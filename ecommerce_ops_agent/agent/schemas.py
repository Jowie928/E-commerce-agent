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
