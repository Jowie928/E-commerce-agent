from pathlib import Path

from typer.testing import CliRunner

from ecommerce_ops_agent.cli import app
from ecommerce_ops_agent.config import load_agent_config
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_load_agent_config_merges_default_local_and_env(tmp_path: Path, monkeypatch):
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        """
database:
  path: data/default.db
trace:
  path: .traces/default.jsonl
memory:
  path: memory
llm:
  enabled: false
  model: default-model
  base_url: https://api.openai.com/v1
  timeout_seconds: 30
""",
        encoding="utf-8",
    )
    local_config_path.write_text(
        """
database:
  path: data/local.db
llm:
  enabled: true
  api_key: local-key
  model: local-model
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENAI_MODEL", "env-model")

    config = load_agent_config(
        config_path=config_path,
        local_config_path=local_config_path,
    )

    assert config.database.path == Path("data/local.db")
    assert config.trace.path == Path(".traces/default.jsonl")
    assert config.llm.enabled is True
    assert config.llm.api_key == "local-key"
    assert config.llm.model == "env-model"
    assert config.worker.interval_seconds == 300


def test_cli_ask_uses_config_paths_when_cli_paths_are_omitted(tmp_path: Path):
    db_path = tmp_path / "configured.db"
    trace_path = tmp_path / "configured.jsonl"
    memory_dir = tmp_path / "memory"
    memory_dir.mkdir()
    (memory_dir / "sku_notes.yaml").write_text(
        "SKU-A:\n  note: 配置文件里的重点品备注\n",
        encoding="utf-8",
    )
    init_db(db_path)
    seed_demo_data(db_path)
    config_path = tmp_path / "agent.yaml"
    config_path.write_text(
        f"""
database:
  path: {db_path.as_posix()}
trace:
  path: {trace_path.as_posix()}
memory:
  path: {memory_dir.as_posix()}
llm:
  enabled: false
  model: ""
  base_url: https://api.openai.com/v1
  timeout_seconds: 30
""",
        encoding="utf-8",
    )

    result = CliRunner().invoke(
        app,
        [
            "ask",
            "SKU-A 为什么有风险？",
            "--config-path",
            str(config_path),
        ],
    )

    assert result.exit_code == 0
    assert "配置文件里的重点品备注" in result.stdout
    assert trace_path.exists()


def test_load_agent_config_reads_worker_settings(tmp_path: Path, monkeypatch):
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        """
worker:
  interval_seconds: 120
  goal: 自动巡检库存风险
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_WORKER_INTERVAL_SECONDS", "60")

    config = load_agent_config(config_path=config_path, local_config_path=local_config_path)

    assert config.worker.interval_seconds == 60
    assert config.worker.goal == "自动巡检库存风险"


def test_load_agent_config_reads_security_token(tmp_path: Path, monkeypatch):
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        """
security:
  api_token: config-token
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("AGENT_API_TOKEN", "env-token")

    config = load_agent_config(config_path=config_path, local_config_path=local_config_path)

    assert config.security.api_token == "env-token"
