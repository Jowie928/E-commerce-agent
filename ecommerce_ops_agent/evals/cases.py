from pydantic import BaseModel


class EvalCase(BaseModel):
    case_id: str
    expected_alert_target: str
    expected_severity: str
    expected_action_type: str


DEFAULT_CASES = [
    EvalCase(
        case_id="stockout_priority_sku",
        expected_alert_target="SKU-A",
        expected_severity="high",
        expected_action_type="create_restock_task",
    )
]
