from ecommerce_ops_agent.agent.schemas import InventoryExplanation, OpsReport


def build_sku_explanation_prompt(explanation: InventoryExplanation) -> str:
    """把结构化库存解释转换成 LLM 润色 prompt。"""
    evidence_lines = "\n".join(
        f"- {item.source_ref}: {item.summary}" for item in explanation.evidence
    )
    memory_lines = "\n".join(f"- {note}" for note in explanation.memory_notes) or "- 无"
    return f"""你是电商库存运营助理。请把下面的结构化证据改写成简洁中文解释。

要求：
- 不要新增证据。
- 不要改变 SKU、库存、销量、断货天数、补货周期、供应缺口和审批要求。
- 不要改变建议补货量、目标库存、供应商和供应缺口。
- 不要改变已有待处理任务编号和任务状态。
- 不要说已经执行补货；只能说建议动作需要人工审批。
- 输出一段中文，不要输出 JSON。

结构化证据：
SKU: {explanation.sku}
风险等级: {explanation.severity}
当前可用库存: {explanation.available_stock}
平台仓库存: {explanation.on_hand}
在途库存: {explanation.in_transit}
日均销量: {explanation.daily_sales:g}
预计断货天数: {explanation.days_until_stockout}
补货周期: {explanation.lead_time_days}
供应缺口: {explanation.risk_gap_days}
建议动作: {explanation.recommended_action_id}
建议补货量: {explanation.suggested_quantity}
目标库存: {explanation.target_stock}
原始补货缺口: {explanation.raw_restock_quantity}
MOQ 取整后补货量: {explanation.rounded_restock_quantity}
建议供应商: {explanation.supplier_code}
供应商名称: {explanation.supplier_name}
供应商库存: {explanation.supplier_stock}
最小起订量: {explanation.min_order_quantity}
供应商是否不足: {explanation.supplier_limited}
剩余未满足数量: {explanation.unfilled_quantity}
已有待处理任务: {explanation.pending_task_id}
已有任务状态: {explanation.pending_task_status}
需要审批: {explanation.requires_approval}
业务记忆:
{memory_lines}
证据:
{evidence_lines}

当前确定性解释：
{explanation.explanation}
"""


def build_report_prompt(report: OpsReport) -> str:
    """把结构化运营摘要转换成 LLM 润色 prompt。"""
    action_ids = "、".join(report.action_ids) if report.action_ids else "无"
    return f"""你是电商运营助理。请把下面的运营摘要改写成简洁中文报告。

要求：
- 不要新增证据。
- 不要改变扫描数量、告警数量、高风险数量、动作数量和待处理任务数量。
- 明确说明动作只是建议，仍需人工审批。
- 输出一段中文，不要输出 JSON。

结构化摘要：
扫描 SKU 数: {report.scanned_skus}
告警数量: {report.alerts}
高风险数量: {report.high_risk_alerts}
动作建议数量: {report.actions}
待处理任务数量: {report.pending_tasks}
动作建议编号: {action_ids}

当前确定性报告：
{report.summary}
"""
