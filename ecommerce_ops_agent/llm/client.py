import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


class TextGenerator(Protocol):
    """可替换的文本生成接口。

    测试里可以传入 FakeLLMClient；生产环境可以传 OpenAIResponsesClient。
    """

    def generate_text(self, *, purpose: str, prompt: str) -> str:
        ...


@dataclass(frozen=True)
class LLMConfig:
    """LLM 调用配置。

    enabled 表示用户是否想启用 LLM；is_configured 表示是否已经具备真实调用条件。
    OPENAI_MODEL 不在代码里给默认值，避免把模型选择写死在项目里。
    """

    enabled: bool = False
    api_key: str | None = None
    model: str | None = None
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: int = 30

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key and self.model)


class LLMClientError(RuntimeError):
    """LLM 调用失败。"""


class OpenAIResponsesClient:
    """OpenAI Responses API 的极简客户端。

    不引入 SDK 依赖，减少第一版接入成本。后续如果要流式输出、工具调用或更复杂能力，
    可以把这个类替换成官方 SDK 封装。
    """

    def __init__(self, config: LLMConfig) -> None:
        if not config.is_configured:
            raise ValueError("启用 LLM 需要同时配置 OPENAI_API_KEY 和 OPENAI_MODEL。")
        self.config = config

    def generate_text(self, *, purpose: str, prompt: str) -> str:
        body = {
            "model": self.config.model,
            "input": prompt,
            "metadata": {"purpose": purpose},
        }
        request = urllib.request.Request(
            f"{self.config.base_url}/responses",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise LLMClientError(f"LLM 请求失败：{exc}") from exc

        text = self._extract_output_text(payload)
        if not text:
            raise LLMClientError("LLM 响应里没有可用文本。")
        return text

    def _extract_output_text(self, payload: dict) -> str:
        if payload.get("output_text"):
            return str(payload["output_text"])

        parts: list[str] = []
        for item in payload.get("output", []):
            for content in item.get("content", []):
                if "text" in content:
                    parts.append(str(content["text"]))
        return "".join(parts).strip()
