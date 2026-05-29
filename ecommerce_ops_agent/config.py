import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class DatabaseSettings:
    path: Path = Path("data/ecommerce_agent.db")


@dataclass(frozen=True)
class TraceSettings:
    path: Path = Path(".traces/latest.jsonl")


@dataclass(frozen=True)
class MemorySettings:
    path: Path = Path("memory")


@dataclass(frozen=True)
class LLMSettings:
    enabled: bool = False
    api_key: str | None = None
    model: str | None = None
    base_url: str = "https://api.openai.com/v1"
    timeout_seconds: int = 30


@dataclass(frozen=True)
class WorkerSettings:
    interval_seconds: int = 300
    goal: str = "检查库存并提出补货建议"


@dataclass(frozen=True)
class SecuritySettings:
    api_token: str | None = None


@dataclass(frozen=True)
class AgentConfig:
    database: DatabaseSettings = field(default_factory=DatabaseSettings)
    trace: TraceSettings = field(default_factory=TraceSettings)
    memory: MemorySettings = field(default_factory=MemorySettings)
    llm: LLMSettings = field(default_factory=LLMSettings)
    worker: WorkerSettings = field(default_factory=WorkerSettings)
    security: SecuritySettings = field(default_factory=SecuritySettings)


def load_agent_config(
    config_path: Path = Path("config/agent.yaml"),
    local_config_path: Path = Path("config/agent.local.yaml"),
) -> AgentConfig:
    """加载 Agent 配置。

    优先级：环境变量 > agent.local.yaml > agent.yaml > 代码默认值。
    CLI 参数在 cli.py 里最后覆盖。
    """
    data = _agent_config_to_dict(AgentConfig())
    data = _deep_merge(data, _read_yaml(config_path))
    data = _deep_merge(data, _read_yaml(local_config_path))
    data = _deep_merge(data, _env_overrides())
    return _dict_to_agent_config(data)


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data or {}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _env_overrides() -> dict[str, Any]:
    llm: dict[str, Any] = {}
    worker: dict[str, Any] = {}
    security: dict[str, Any] = {}
    if os.getenv("LLM_ENABLED") is not None:
        llm["enabled"] = os.getenv("LLM_ENABLED", "").lower() in {"1", "true", "yes", "on"}
    if os.getenv("OPENAI_API_KEY"):
        llm["api_key"] = os.getenv("OPENAI_API_KEY")
    if os.getenv("OPENAI_MODEL"):
        llm["model"] = os.getenv("OPENAI_MODEL")
    if os.getenv("OPENAI_BASE_URL"):
        llm["base_url"] = os.getenv("OPENAI_BASE_URL")
    if os.getenv("OPENAI_TIMEOUT_SECONDS"):
        llm["timeout_seconds"] = int(os.getenv("OPENAI_TIMEOUT_SECONDS", "30"))
    if os.getenv("AGENT_WORKER_INTERVAL_SECONDS"):
        worker["interval_seconds"] = int(os.getenv("AGENT_WORKER_INTERVAL_SECONDS", "300"))
    if os.getenv("AGENT_WORKER_GOAL"):
        worker["goal"] = os.getenv("AGENT_WORKER_GOAL")
    if os.getenv("AGENT_API_TOKEN"):
        security["api_token"] = os.getenv("AGENT_API_TOKEN")
    overrides: dict[str, Any] = {}
    if llm:
        overrides["llm"] = llm
    if worker:
        overrides["worker"] = worker
    if security:
        overrides["security"] = security
    return overrides


def _agent_config_to_dict(config: AgentConfig) -> dict[str, Any]:
    return {
        "database": {"path": str(config.database.path)},
        "trace": {"path": str(config.trace.path)},
        "memory": {"path": str(config.memory.path)},
        "llm": {
            "enabled": config.llm.enabled,
            "api_key": config.llm.api_key,
            "model": config.llm.model,
            "base_url": config.llm.base_url,
            "timeout_seconds": config.llm.timeout_seconds,
        },
        "worker": {
            "interval_seconds": config.worker.interval_seconds,
            "goal": config.worker.goal,
        },
        "security": {
            "api_token": config.security.api_token,
        },
    }


def _dict_to_agent_config(data: dict[str, Any]) -> AgentConfig:
    database = data.get("database", {})
    trace = data.get("trace", {})
    memory = data.get("memory", {})
    llm = data.get("llm", {})
    worker = data.get("worker", {})
    security = data.get("security", {})
    return AgentConfig(
        database=DatabaseSettings(path=Path(database.get("path", "data/ecommerce_agent.db"))),
        trace=TraceSettings(path=Path(trace.get("path", ".traces/latest.jsonl"))),
        memory=MemorySettings(path=Path(memory.get("path", "memory"))),
        llm=LLMSettings(
            enabled=bool(llm.get("enabled", False)),
            api_key=llm.get("api_key"),
            model=llm.get("model") or None,
            base_url=str(llm.get("base_url", "https://api.openai.com/v1")).rstrip("/"),
            timeout_seconds=int(llm.get("timeout_seconds", 30)),
        ),
        worker=WorkerSettings(
            interval_seconds=int(worker.get("interval_seconds", 300)),
            goal=str(worker.get("goal", "检查库存并提出补货建议")),
        ),
        security=SecuritySettings(
            api_token=security.get("api_token") or None,
        ),
    )
