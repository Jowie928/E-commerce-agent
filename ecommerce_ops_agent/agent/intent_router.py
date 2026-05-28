import re
from dataclasses import dataclass


@dataclass(frozen=True)
class RoutedIntent:
    """IntentRouter 的路由结果。

    intent 是识别出的意图；sku 是问题里提到的商品编码。
    当前版本先用规则识别，后续可以把这个边界替换成 LLM 或更强的分类器。
    """

    intent: str
    sku: str | None = None


class IntentRouter:
    """把用户自然语言问题分发到已有 Agent 能力。

    它不直接回答问题，只判断应该调用 explain、tick、report 还是动作建议摘要。
    """

    def route(self, question: str) -> RoutedIntent:
        sku = self._extract_sku(question)
        lower_question = question.lower()

        if sku and any(word in question for word in ["为什么", "原因", "解释"]):
            return RoutedIntent(intent="explain_sku", sku=sku)
        if any(word in question for word in ["报告", "摘要", "总结", "汇总"]):
            return RoutedIntent(intent="report")
        if any(word in question for word in ["批准", "审批", "动作", "建议"]):
            return RoutedIntent(intent="action_proposals", sku=sku)
        if "risk" in lower_question or any(word in question for word in ["风险", "告警", "库存"]):
            return RoutedIntent(intent="inventory_risks", sku=sku)
        return RoutedIntent(intent="unknown", sku=sku)

    def _extract_sku(self, question: str) -> str | None:
        match = re.search(r"\bSKU-[A-Z0-9_-]+\b", question, flags=re.IGNORECASE)
        return match.group(0).upper() if match else None
