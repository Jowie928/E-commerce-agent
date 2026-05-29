from typer.testing import CliRunner
from sqlmodel import select

from ecommerce_ops_agent.cli import app
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import AgentRunRecord, WorkerJobRecord, utc_now
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_cli_version_command():
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "E-commerce Ops Agent" in result.stdout


def test_cli_explain_command_prints_inventory_evidence(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "explain",
            "SKU-A",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "SKU-A 是高风险库存项" in result.stdout
    assert "当前可用库存: 20" in result.stdout
    assert "预计断货时间: 2.0 天" in result.stdout
    assert "建议补货量: 200" in result.stdout
    assert "建议供应商: SUP-1" in result.stdout


def test_cli_tick_command_prints_restock_plan(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "tick",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "ACT-RESTOCK-SKU-A" in result.stdout
    assert "SUP-1" in result.stdout
    assert "200" in result.stdout


def test_cli_ask_command_answers_sku_question(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "ask",
            "SKU-A 为什么有风险？",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "意图: explain_sku" in result.stdout
    assert "供应缺口约 14.0 天" in result.stdout


def test_cli_report_command_prints_operational_summary(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "report",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "本次扫描 3 个 SKU" in result.stdout
    assert "ACT-RESTOCK-SKU-A" in result.stdout


def test_cli_reject_command_records_reason(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    result = runner.invoke(
        app,
        [
            "reject",
            "ACT-RESTOCK-SKU-A",
            "--reason",
            "先人工复核供应商库存",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "已拒绝动作 ACT-RESTOCK-SKU-A" in result.stdout


def test_cli_tasks_complete_and_cancel_commands(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    approve_result = runner.invoke(
        app,
        [
            "approve",
            "ACT-RESTOCK-SKU-A",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert approve_result.exit_code == 0

    tasks_result = runner.invoke(
        app,
        [
            "tasks",
            "--db-path",
            str(db_path),
        ],
    )
    assert tasks_result.exit_code == 0
    assert "TASK-ACT-RESTOCK-SKU-A" in tasks_result.stdout
    assert "pending" in tasks_result.stdout

    complete_result = runner.invoke(
        app,
        [
            "complete",
            "TASK-ACT-RESTOCK-SKU-A",
            "--actual-quantity",
            "200",
            "--note",
            "已向 SUP-1 下单",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert complete_result.exit_code == 0
    assert "已完成任务 TASK-ACT-RESTOCK-SKU-A" in complete_result.stdout

    approve_sku_c = runner.invoke(
        app,
        [
            "approve",
            "ACT-RESTOCK-SKU-C",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert approve_sku_c.exit_code == 0

    cancel_result = runner.invoke(
        app,
        [
            "cancel",
            "TASK-ACT-RESTOCK-SKU-C",
            "--reason",
            "供应商库存需要人工复核",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert cancel_result.exit_code == 0
    assert "已取消任务 TASK-ACT-RESTOCK-SKU-C" in cancel_result.stdout


def test_cli_agent_run_status_and_approve_commands(tmp_path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    run_result = runner.invoke(
        app,
        [
            "run-goal",
            "检查库存并提出补货建议",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert run_result.exit_code == 0
    assert "waiting_for_approval" in run_result.stdout
    assert "ACT-RESTOCK-SKU-A" in run_result.stdout
    with get_session(db_path) as session:
        run = session.exec(select(AgentRunRecord)).one()

    status_result = runner.invoke(
        app,
        [
            "run-status",
            run.run_id,
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert status_result.exit_code == 0
    assert "observe_inventory" in status_result.stdout
    assert "wait_for_approval" in status_result.stdout

    events_result = runner.invoke(
        app,
        [
            "events",
            run.run_id,
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert events_result.exit_code == 0
    assert "observe_inventory" in events_result.stdout
    assert "wait_for_approval" in events_result.stdout

    approve_result = runner.invoke(
        app,
        [
            "run-approve",
            run.run_id,
            "ACT-RESTOCK-SKU-A",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert approve_result.exit_code == 0
    assert "completed" in approve_result.stdout


def test_cli_agent_command_runs_shell(tmp_path):
    db_path = tmp_path / "agent.db"
    trace_path = tmp_path / "agent-trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    result = CliRunner().invoke(
        app,
        [
            "agent",
            "检查库存并提出补货建议",
            "--db-path",
            str(db_path),
            "--trace-path",
            str(trace_path),
        ],
    )

    assert result.exit_code == 0
    assert "Route: inventory_check" in result.stdout
    assert "waiting_for_approval" in result.stdout
    assert "ACT-RESTOCK-SKU-A" in result.stdout


def test_cli_demo_status_and_approve_latest_simplify_trial_flow(tmp_path):
    db_path = tmp_path / "simple.db"
    trace_path = tmp_path / "simple-trace.jsonl"
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        "\n".join(
            [
                "database:",
                f"  path: {db_path.as_posix()}",
                "trace:",
                f"  path: {trace_path.as_posix()}",
                "memory:",
                "  path: memory",
            ]
        ),
        encoding="utf-8",
    )

    runner = CliRunner()
    demo_result = runner.invoke(
        app,
        [
            "demo",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert demo_result.exit_code == 0
    assert "waiting_for_approval" in demo_result.stdout
    assert "ACT-RESTOCK-SKU-A" in demo_result.stdout

    status_result = runner.invoke(
        app,
        [
            "status",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert status_result.exit_code == 0
    assert "observe_inventory" in status_result.stdout
    assert "wait_for_approval" in status_result.stdout

    approve_result = runner.invoke(
        app,
        [
            "approve-latest",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert approve_result.exit_code == 0
    assert "completed" in approve_result.stdout
    assert "ACT-RESTOCK-SKU-A" in approve_result.stdout

    tasks_result = runner.invoke(
        app,
        [
            "tasks",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )
    assert tasks_result.exit_code == 0
    assert "TASK-ACT-RESTOCK-SKU-A" in tasks_result.stdout


def test_cli_serve_starts_api_app_from_config(tmp_path, monkeypatch):
    db_path = tmp_path / "serve.db"
    trace_path = tmp_path / "serve-trace.jsonl"
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        "\n".join(
            [
                "database:",
                f"  path: {db_path.as_posix()}",
                "trace:",
                f"  path: {trace_path.as_posix()}",
                "memory:",
                "  path: memory",
            ]
        ),
        encoding="utf-8",
    )
    captured = {}

    def fake_run_api_server(api_app, host: str, port: int) -> None:
        captured["title"] = api_app.title
        captured["host"] = host
        captured["port"] = port

    monkeypatch.setattr(
        "ecommerce_ops_agent.cli._run_api_server",
        fake_run_api_server,
    )

    result = CliRunner().invoke(
        app,
        [
            "serve",
            "--host",
            "0.0.0.0",
            "--port",
            "9010",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert result.exit_code == 0
    assert captured == {
        "title": "E-commerce Ops Agent API",
        "host": "0.0.0.0",
        "port": 9010,
    }


def test_cli_serve_with_worker_starts_scheduler_thread(tmp_path, monkeypatch):
    db_path = tmp_path / "serve-worker.db"
    trace_path = tmp_path / "serve-worker-trace.jsonl"
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        "\n".join(
            [
                "database:",
                f"  path: {db_path.as_posix()}",
                "trace:",
                f"  path: {trace_path.as_posix()}",
                "memory:",
                "  path: memory",
                "worker:",
                "  interval_seconds: 17",
                "  goal: 自动巡检库存风险",
            ]
        ),
        encoding="utf-8",
    )
    captured = {}

    def fake_start_scheduler_thread(
        *,
        db_path,
        trace_path,
        interval_seconds,
        goal,
    ):
        captured["worker"] = {
            "db_path": db_path,
            "trace_path": trace_path,
            "interval_seconds": interval_seconds,
            "goal": goal,
        }
        return object()

    def fake_run_api_server(api_app, host: str, port: int) -> None:
        captured["api"] = {
            "title": api_app.title,
            "host": host,
            "port": port,
        }

    monkeypatch.setattr(
        "ecommerce_ops_agent.cli._start_scheduler_thread",
        fake_start_scheduler_thread,
        raising=False,
    )
    monkeypatch.setattr(
        "ecommerce_ops_agent.cli._run_api_server",
        fake_run_api_server,
    )

    result = CliRunner().invoke(
        app,
        [
            "serve",
            "--with-worker",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert result.exit_code == 0
    assert captured["api"]["title"] == "E-commerce Ops Agent API"
    assert captured["worker"] == {
        "db_path": db_path,
        "trace_path": trace_path,
        "interval_seconds": 17,
        "goal": "自动巡检库存风险",
    }
    assert "Worker scheduler started" in result.stdout


def test_cli_trigger_and_inbox_show_background_work_queue(tmp_path):
    db_path = tmp_path / "worker.db"
    trace_path = tmp_path / "worker-trace.jsonl"
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        "\n".join(
            [
                "database:",
                f"  path: {db_path.as_posix()}",
                "trace:",
                f"  path: {trace_path.as_posix()}",
                "memory:",
                "  path: memory",
                "worker:",
                "  interval_seconds: 300",
                "  goal: 检查库存并提出补货建议",
            ]
        ),
        encoding="utf-8",
    )
    init_db(db_path)
    seed_demo_data(db_path)

    runner = CliRunner()
    trigger_result = runner.invoke(
        app,
        [
            "trigger",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert trigger_result.exit_code == 0
    assert "waiting_for_approval" in trigger_result.stdout
    assert "ACT-RESTOCK-SKU-A" in trigger_result.stdout

    inbox_result = runner.invoke(
        app,
        [
            "inbox",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert inbox_result.exit_code == 0
    assert "Waiting AgentRuns" in inbox_result.stdout
    assert "ACT-RESTOCK-SKU-A" in inbox_result.stdout

    skipped_result = runner.invoke(
        app,
        [
            "trigger",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert skipped_result.exit_code == 0
    assert "已有等待审批的 AgentRun" in skipped_result.stdout


def test_cli_retry_job_retries_failed_worker_job(tmp_path):
    db_path = tmp_path / "retry.db"
    trace_path = tmp_path / "retry-trace.jsonl"
    config_path = tmp_path / "agent.yaml"
    local_config_path = tmp_path / "agent.local.yaml"
    config_path.write_text(
        "\n".join(
            [
                "database:",
                f"  path: {db_path.as_posix()}",
                "trace:",
                f"  path: {trace_path.as_posix()}",
                "memory:",
                "  path: memory",
            ]
        ),
        encoding="utf-8",
    )
    init_db(db_path)
    seed_demo_data(db_path)
    with get_session(db_path) as session:
        session.add(
            WorkerJobRecord(
                job_id="JOB-FAILED",
                trigger_type="scheduled",
                status="failed",
                error_message="database unavailable",
                retry_count=0,
                max_retries=1,
                finished_at=utc_now(),
            )
        )
        session.commit()

    result = CliRunner().invoke(
        app,
        [
            "retry-job",
            "JOB-FAILED",
            "--config-path",
            str(config_path),
            "--local-config-path",
            str(local_config_path),
        ],
    )

    assert result.exit_code == 0
    assert "waiting_for_approval" in result.stdout
