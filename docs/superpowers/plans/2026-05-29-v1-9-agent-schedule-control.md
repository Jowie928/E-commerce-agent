# V1.9 Agent Schedule Control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a persistent schedule control plane so the Agent can be viewed, paused, resumed, triggered immediately, and run from `serve --with-worker`.

**Architecture:** Keep `AgentWorker` responsible for one trigger attempt. Add `AgentScheduler` as a small orchestration layer that stores schedule state in SQLite, decides whether a scheduled run is due, and delegates execution to `AgentWorker`. Expose schedule control through FastAPI and start the scheduler loop from CLI only when `serve --with-worker` is requested.

**Tech Stack:** Python, SQLModel, FastAPI, Typer, pytest.

---

### Task 1: Persistent Schedule Model And Service

**Files:**
- Modify: `ecommerce_ops_agent/data/models.py`
- Create: `ecommerce_ops_agent/agent/scheduler.py`
- Test: `tests/test_agent_schedule.py`

- [ ] **Step 1: Write failing tests**

Add tests for default schedule creation, pause/resume persistence, `run_now`, and due-run behavior.

- [ ] **Step 2: Verify red**

Run: `python -m pytest tests/test_agent_schedule.py -v --basetemp=.pytest_tmp`

Expected: fails because `ecommerce_ops_agent.agent.scheduler` and `AgentScheduleRecord` do not exist.

- [ ] **Step 3: Implement model and service**

Add `AgentScheduleRecord` with `schedule_id`, `enabled`, `interval_seconds`, `goal`, `next_run_at`, `last_run_at`, `updated_at`.

Create `AgentScheduler` with `get_schedule`, `update_schedule`, `pause`, `resume`, `run_now`, `run_due_once`, and `run_loop`.

- [ ] **Step 4: Verify green**

Run: `python -m pytest tests/test_agent_schedule.py -v --basetemp=.pytest_tmp`

Expected: all schedule tests pass.

### Task 2: API Control Plane

**Files:**
- Modify: `ecommerce_ops_agent/api.py`
- Test: `tests/test_agent_schedule.py`, `tests/test_agent_production_runtime.py`

- [ ] **Step 1: Write failing API tests**

Add tests for `GET /agent/schedule`, `PUT /agent/schedule`, `POST /agent/schedule/pause`, `POST /agent/schedule/resume`, `POST /agent/schedule/run-now`, and `GET /agent/worker/jobs?limit=N`.

- [ ] **Step 2: Verify red**

Run: `python -m pytest tests/test_agent_schedule.py -v --basetemp=.pytest_tmp`

Expected: API tests fail with 404 routes.

- [ ] **Step 3: Implement API routes**

Wire routes to `AgentScheduler`, reuse existing token auth, and keep `/health` open.

- [ ] **Step 4: Verify green**

Run: `python -m pytest tests/test_agent_schedule.py tests/test_agent_production_runtime.py -v --basetemp=.pytest_tmp`

Expected: tests pass.

### Task 3: CLI Service Loop

**Files:**
- Modify: `ecommerce_ops_agent/cli.py`
- Test: `tests/test_cli.py`

- [ ] **Step 1: Write failing CLI test**

Extend `serve` test to pass `--with-worker` and assert `_start_scheduler_thread` is called before `_run_api_server`.

- [ ] **Step 2: Verify red**

Run: `python -m pytest tests/test_cli.py::test_cli_serve_with_worker_starts_scheduler_thread -v --basetemp=.pytest_tmp`

Expected: fails because `--with-worker` is not a CLI option.

- [ ] **Step 3: Implement CLI option**

Add `_start_scheduler_thread` helper using a daemon thread and `AgentScheduler.run_loop`. Add `--with-worker` to `serve`.

- [ ] **Step 4: Verify green**

Run: `python -m pytest tests/test_cli.py::test_cli_serve_with_worker_starts_scheduler_thread -v --basetemp=.pytest_tmp`

Expected: test passes.

### Task 4: Documentation And Full Verification

**Files:**
- Modify: `README.md`
- Modify: `docs/workflow-cn.md`
- Modify: `docs/architecture-cn.md`
- Modify: `docs/current-agent-framework-cn.md`
- Modify: `docs/source-code-walkthrough-cn.md`

- [ ] **Step 1: Update docs**

Document `AgentScheduleRecord`, `AgentScheduler`, schedule routes, worker job history, and `serve --with-worker`.

- [ ] **Step 2: Run focused tests**

Run: `python -m pytest tests/test_agent_schedule.py tests/test_agent_production_runtime.py tests/test_cli.py::test_cli_serve_with_worker_starts_scheduler_thread -v --basetemp=.pytest_tmp`

Expected: all focused tests pass.

- [ ] **Step 3: Run full tests**

Run: `python -m pytest -v --basetemp=.pytest_tmp`

Expected: all tests pass.

- [ ] **Step 4: Commit**

Run: `git add README.md docs ecommerce_ops_agent tests && git commit -m "Agent v1.9 schedule control plane"`
