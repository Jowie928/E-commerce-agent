# 电商运营 Agent 工作流

下文中的 `agent` 是命令别名；当前项目可直接使用 `python -m ecommerce_ops_agent.cli`。

当前有两种使用方式：

```text
CLI（命令行界面）：你在终端里输入命令。
API（外部接口）：别的程序通过 HTTP 路由调用 Agent。
```

新版新增的核心是 `AgentShell` 和 `AgentRuntime`。`AgentShell` 是 Agent 统一入口，先接收自然语言目标；`GoalRouter` 是目标路由器，判断目标属于哪种能力；`AgentRuntime` 不是只打印一次命令结果，而是把一次目标执行保存成 AgentRun（Agent 运行），并记录每个步骤。

如果只是试用，最短流程是：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli agent "检查库存并提出补货建议"
python -m ecommerce_ops_agent.cli status
python -m ecommerce_ops_agent.cli events
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli tasks
```

含义是：

```text
seed = 准备演示数据
agent = 把目标交给 AgentShell，由它选择当前支持的执行链路
status = 查看最近一次 AgentRun
events = 查看最近一次 AgentRun 的运行事件流
approve-latest = 批准最近一次待审批动作
tasks = 查看审批后创建的运营任务
```

如果想试“后台触发”版本，流程是：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli trigger
python -m ecommerce_ops_agent.cli inbox
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli inbox
```

含义是：

```text
trigger = 后台工作器手动触发一次检查
inbox = 查看等待审批的 AgentRun 和 pending 任务
approve-latest = 批准最近一次待审批动作
```

默认配置文件是 `config/agent.yaml`。本机私密配置可以写到 `config/agent.local.yaml`，这个文件会被 `.gitignore` 忽略，适合保存 LLM API key 和 Agent API token。

配置优先级：

```text
CLI 参数 > 环境变量 > config/agent.local.yaml > config/agent.yaml > 代码默认值
```

## agent seed

用户看到什么：CLI 输出 demo 数据已写入数据库路径。

系统内部做什么：`ecommerce_ops_agent/data/seed.py` 调用 `init_db` 创建 SQLite 表，并写入组织、店铺、SKU、库存快照、供应商、运输规则和补货策略。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/database.py`、`ecommerce_ops_agent/data/models.py`、`ecommerce_ops_agent/data/seed.py`。

为什么这样设计：先用可复现假数据验证业务闭环，避免接入真实数据库带来安全和隐私风险。

## agent demo

用户看到什么：CLI 自动准备 demo 数据，然后输出一次 AgentRun 的 Run ID、状态、动作建议和步骤表。

系统内部做什么：`demo` 先调用 `seed_demo_data`，再调用 `AgentRuntime.start_run`。如果发现需要审批的动作，就停在 `waiting_for_approval`，并提示下一步可以运行 `approve-latest`。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/seed.py`、`ecommerce_ops_agent/agent/runtime.py`。

为什么这样设计：它是给人试用的简洁入口，不要求你先理解 `db_path`、`trace_path`、`RUN_ID` 和 `ACTION_ID`。

## agent GOAL

用户看到什么：CLI 输出 Route（路由结果）、AgentRun 的 Run ID、状态、动作建议和步骤表。

系统内部做什么：`agent` 命令先调用 `AgentShell.run(goal)`。`AgentShell` 会把目标交给 `GoalRouter.route(goal)` 判断。如果目标里包含库存、补货、断货、SKU 或巡检，就识别成 `inventory_check`（库存巡检），再调用 `AgentRuntime.start_run(goal)` 创建一次 AgentRun。如果目标不支持，例如退款，会直接报错，不会错误地创建库存巡检 Run。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/shell.py`、`ecommerce_ops_agent/agent/runtime.py`。

为什么这样设计：这一步让项目更像真正 Agent。你不再直接调用某个内部运行器，而是先把“我要做什么”交给 Agent，再由 Agent 判断当前会不会做、该走哪条链路。

示例：

```powershell
python -m ecommerce_ops_agent.cli agent "检查库存并提出补货建议"
```

内部顺序：

```text
agent 命令
  -> AgentShell.run（Agent 统一入口）
      -> GoalRouter.route（目标路由器）
          -> intent = inventory_check（识别为库存巡检）
      -> AgentRuntime.start_run（创建一次 AgentRun）
          -> observe_inventory（观察库存）
          -> detect_risk（检测风险）
          -> plan_action（生成动作建议）
          -> check_guardrail（安全检查）
          -> wait_for_approval（暂停等待审批）
```

## agent tick

用户看到什么：CLI 输出库存风险表格，并显示生成了多少个 action proposal（动作建议）。动作建议里现在包含建议补货量、供应商和是否存在供应商缺口。

系统内部做什么：`run_tick` 读取库存上下文，检测断货风险，规划补货 action，检查当前是否已有 pending（待处理）补货任务，经过 guardrail 后返回待审批 actions，并写入 JSONL trace。Planner（计划器）会用日均销量、补货周期、安全库存、MOQ（最小起订量）和供应商库存计算建议补货量。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/gateway/data_gateway.py`、`ecommerce_ops_agent/detectors/inventory_risk.py`、`ecommerce_ops_agent/agent/planner.py`、`ecommerce_ops_agent/guardrails/policy.py`、`ecommerce_ops_agent/observability/trace.py`。

为什么这样设计：主动扫描让 Agent 像运营助理一样发现问题，但 tick 阶段不写业务任务，降低误操作风险。

SKU-A 当前示例：目标库存 230 件，当前可用 20 件，原始补货缺口 210 件；SUP-1 的 MOQ 是 50 件，取整后需要 250 件，但供应商只有 200 件，所以建议补货 200 件，并标记仍缺 10 件。

如果 SKU-A 已经有 pending 补货任务，`tick` 会继续保留风险告警，但不会重复生成 `ACT-RESTOCK-SKU-A`。这表示 Agent 知道“这个问题已经进入任务处理队列”。

## agent approve

用户看到什么：CLI 输出已创建补货任务，包含任务 ID。

系统内部做什么：系统重新运行 tick 找到指定 action，通过 `ToolRegistry` 执行 `create_restock_task`，向 `OpsTask` 表写入 pending 任务，并记录 approval trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/tools/registry.py`、`ecommerce_ops_agent/tools/ops_tasks.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：把建议和执行拆开，确保写操作有明确的人工确认点和可审计记录。

## agent run-goal

用户看到什么：CLI 输出一个 Run ID（运行编号）、目标、状态、动作建议和步骤表。状态通常会停在 `waiting_for_approval`（等待审批）。

系统内部做什么：`AgentRuntime.start_run(goal)` 创建一条 `AgentRunRecord`，然后依次执行 `observe_inventory`、`detect_risk`、`plan_action`、`check_guardrail`。如果有需要审批的动作，就追加 `wait_for_approval` 步骤，并把运行状态保存为 `waiting_for_approval`。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/data/models.py`、`ecommerce_ops_agent/gateway/data_gateway.py`、`ecommerce_ops_agent/detectors/inventory_risk.py`、`ecommerce_ops_agent/agent/planner.py`、`ecommerce_ops_agent/guardrails/policy.py`。

为什么这样设计：这一步让项目更接近真正 Agent。它不只是“跑一个命令后结束”，而是有运行编号、步骤记录、暂停状态和后续恢复入口。

示例：

```powershell
python -m ecommerce_ops_agent.cli run-goal "检查库存并提出补货建议"
```

内部顺序：

```text
run-goal
  -> AgentRuntime.start_run
      -> 保存 AgentRunRecord
      -> observe_inventory（观察库存）
      -> detect_risk（检测风险）
      -> plan_action（生成动作建议）
      -> check_guardrail（安全检查）
      -> wait_for_approval（暂停等待审批）
```

## agent run-status

用户看到什么：CLI 输出某次 AgentRun 的当前状态和每一步记录。

系统内部做什么：`AgentRuntime.get_run(run_id)` 从数据库读取 `AgentRunRecord` 和对应的 `AgentRunStepRecord`，再组装成 `AgentRunView` 给 CLI 打印。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：真实 Agent 需要能被追踪。你不能只知道最终结果，还要知道它卡在哪一步、为什么卡住、等待哪个动作审批。

示例：

```powershell
python -m ecommerce_ops_agent.cli run-status RUN-xxxxxxxxxxxx
```

## agent status

用户看到什么：CLI 输出最近一次 AgentRun 的当前状态和每一步记录。

系统内部做什么：如果你不传 `run_id`，`status` 会从 `AgentRunRecord` 里找到最近一次运行，再调用 `AgentRuntime.get_run`。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：试用时不需要手动复制 Run ID。需要精确查看某一次运行时，仍然可以用 `run-status RUN_ID`。

## agent events

用户看到什么：CLI 输出最近一次 AgentRun 的事件表，例如 `observe_inventory`、`detect_risk`、`plan_action`、`check_guardrail`、`wait_for_approval`。

系统内部做什么：如果你不传 `run_id`，`events` 会读取最近一次 `AgentRunRecord`，再调用 `AgentRuntime.get_events(run_id)`，把 `AgentRunStepRecord` 转成事件流。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：`status` 更像状态页，`events` 更像运行日志。后续前端可以直接用事件流展示 Agent 正在做什么。

## agent run-approve

用户看到什么：CLI 输出同一个 Run ID 的新状态。审批后状态会变成 `completed`（已完成），步骤里会多出 `execute_tool` 和 `record_result`。

系统内部做什么：`AgentRuntime.approve_run(run_id, action_id)` 读取之前暂停的运行，从 `result_json` 里找到对应 action，调用 `ToolRegistry.execute` 执行白名单工具，创建 `OpsTask`，然后更新运行状态。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/tools/registry.py`、`ecommerce_ops_agent/tools/ops_tasks.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：这就是“暂停 -> 人工审批 -> 恢复执行”的最小闭环。相比旧的 `approve ACTION_ID`，它能保留这次 AgentRun 的完整上下文和步骤。

示例：

```powershell
python -m ecommerce_ops_agent.cli run-approve RUN-xxxxxxxxxxxx ACT-RESTOCK-SKU-A
```

## agent approve-latest

用户看到什么：CLI 自动批准最近一次 `waiting_for_approval` 的 AgentRun，并输出更新后的运行状态。正常会变成 `completed`。

系统内部做什么：`approve-latest` 会查找最近一条状态为 `waiting_for_approval` 的 `AgentRunRecord`，读取它的第一个 `action_id`，再调用 `AgentRuntime.approve_run`。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/tools/registry.py`、`ecommerce_ops_agent/tools/ops_tasks.py`。

为什么这样设计：试用时不需要手动复制 Run ID 和 Action ID。它默认批准最近一次待审批动作，所以仍然保留了“人工明确批准”这个步骤。

## agent trigger

用户看到什么：CLI 输出一次由后台工作器触发出来的 AgentRun。如果已经有 AgentRun 停在 `waiting_for_approval`，默认会提示跳过，不重复生成同样的待审批建议。

系统内部做什么：`trigger` 读取配置里的 `worker.goal`，创建 `AgentWorker(db_path, trace_path)`，然后调用 `trigger_once()`。`AgentWorker` 会先创建一条 `WorkerJobRecord`（worker job，后台任务运行记录），再抢一把 `WorkerLockRecord`（worker lock，运行锁）。如果锁已存在，说明可能已有 worker 在跑，本轮跳过；如果已有等待审批的 Run，也会跳过；如果都没有，就调用 `AgentShell.run(goal)`，再由 `AgentRuntime.start_run` 创建新的 Run。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/worker.py`、`ecommerce_ops_agent/agent/shell.py`、`ecommerce_ops_agent/agent/inbox.py`、`ecommerce_ops_agent/agent/runtime.py`。

为什么这样设计：这一步让 Agent 不再只靠人手动 `run-goal`。后台工作器可以按规则产生待审批事项，但仍然不会越过人工审批。job 记录让你知道每次后台触发是 completed（完成）、skipped（跳过）还是 failed（失败）；运行锁避免同一个本地 worker 同时触发两轮。

示例：

```powershell
python -m ecommerce_ops_agent.cli trigger
python -m ecommerce_ops_agent.cli trigger --force
```

`--force` 的意思是即使已有等待审批 Run，也强制再触发一次。普通试用不建议加。

## agent inbox

用户看到什么：CLI 输出当前待处理中心，包括等待审批的 AgentRun、等待审批的 action 数量，以及 pending OpsTask 数量。

系统内部做什么：`get_agent_inbox(db_path)` 查询 `AgentRunRecord` 里状态为 `waiting_for_approval` 的运行，再查询 `OpsTask` 里状态为 `pending` 的任务，组装成 `AgentInboxView`。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/inbox.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：以前你要分别看 `status/events/tasks`。`inbox` 把“现在需要人处理什么”集中到一个入口，后续前端也可以直接做成待办面板。

## agent worker

用户看到什么：CLI 显示 worker 启动，并按间隔触发检查。本地试用时建议加 `--max-cycles`，避免命令一直运行。

系统内部做什么：`worker` 按 `worker.interval_seconds` 循环调用 `AgentWorker.trigger_once()`。每一轮都会写 `WorkerJobRecord`，并先尝试获取 `WorkerLockRecord`。每一轮仍然遵守同样的规则：已有等待审批 Run 时默认跳过，不重复生成建议。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/worker.py`、`ecommerce_ops_agent/config.py`。

为什么这样设计：这是从“手动命令触发”走向“后台 Agent 自己产生待办”的最小版本。它已经有本地 job 记录和本地运行锁，但还不是生产队列，也不是跨多台机器的分布式锁。

示例：

```powershell
python -m ecommerce_ops_agent.cli worker --max-cycles 1
python -m ecommerce_ops_agent.cli worker --interval-seconds 300
```

## AgentScheduler

AgentScheduler 是 Agent 调度器。Scheduler 的意思是“调度器”，这里指“决定什么时候自动触发 AgentWorker 的组件”。

它和 `worker` 命令的区别是：

```text
worker 命令 = 当前终端进程里直接循环触发。
AgentScheduler = 把调度状态写进数据库，再按这个状态决定是否触发。
```

系统内部做什么：

```text
1. 读取 AgentScheduleRecord
2. 如果 enabled=false，就不触发
3. 如果 enabled=true，并且 next_run_at 已经到了，就调用 AgentWorker.trigger_once
4. 触发后更新 last_run_at 和 next_run_at
5. 每次触发仍然会写 WorkerJobRecord
```

涉及代码文件：`ecommerce_ops_agent/agent/scheduler.py`、`ecommerce_ops_agent/agent/worker.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：它让 Agent 的“是否自动运行、多久运行一次、下次什么时候运行”变成可查看、可暂停、可恢复的状态，而不是只藏在一个正在运行的命令行循环里。

## agent retry-job

用户看到什么：CLI 输出新的 retry job 结果。如果重试成功，会看到新的 job_id 和对应 AgentRun；如果原 job 不是 failed，或者已经达到最大重试次数，会报错。

系统内部做什么：`retry-job JOB_ID` 会调用 `AgentWorker.retry_failed_job(job_id)`。它先读取旧的 `WorkerJobRecord`，确认状态是 `failed`，再用 `trigger_type="retry"` 创建一条新的 worker job，并把 `retry_of_job_id` 指回旧 job。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/agent/worker.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：生产级 Agent 不能只记录“失败了”。它至少要知道失败的是哪次后台任务、能不能重试、重试出来的新任务对应哪次旧失败。当前是本地最小版本，后续可以换成真正队列里的重试策略。

示例：

```powershell
python -m ecommerce_ops_agent.cli retry-job JOB-FAILED
```

## agent serve

用户看到什么：CLI 显示 API server 启动地址，默认是 `http://127.0.0.1:8000`。

系统内部做什么：`serve` 读取配置文件，创建 `create_api_app(db_path, trace_path, api_token=config.security.api_token)`，然后用 uvicorn 启动 FastAPI app。如果配置了 `security.api_token` 或环境变量 `AGENT_API_TOKEN`，除 `/health` 外的 API 请求都必须带 `X-Agent-Token` 请求头。加 `--with-worker` 时，CLI 还会启动一个后台线程，运行 `AgentScheduler.run_loop()`。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/api.py`、`ecommerce_ops_agent/agent/scheduler.py`。

为什么这样设计：这一步让 Agent 不再只能通过命令行试用。前端、脚本或其他服务可以通过 HTTP 调用同一套 AgentRuntime。`serve --with-worker` 则让它更像一个常驻 Agent 服务：API 负责控制，调度器负责按时间产生待办。

示例：

```powershell
python -m ecommerce_ops_agent.cli serve
python -m ecommerce_ops_agent.cli serve --with-worker
python -m ecommerce_ops_agent.cli serve --host 0.0.0.0 --port 9010
```

如果设置了 token，API 调用要带：

```text
X-Agent-Token: 你的 token
```

执行审批、完成任务、取消任务时，还可以带：

```text
X-Agent-Actor: 操作者
X-Request-ID: 请求编号
```

这两个字段会写到审计日志里，方便以后追问“是谁在什么时候批准或处理了这个任务”。

## agent tasks

用户看到什么：CLI 输出当前 OpsTask（运营任务）列表，包括任务 ID、SKU、状态、建议补货量和供应商。

系统内部做什么：`list_tasks` 查询 `OpsTask` 表，把 `payload_json` 里的补货参数解析成 `OpsTaskView`，再交给 CLI 打印。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：approve 之后不能让任务只躺在数据库里。`tasks` 是查看任务状态的入口。

## agent complete

用户看到什么：CLI 输出任务已完成。

系统内部做什么：`complete_task` 找到指定 OpsTask，把状态改成 `completed`，把 `actual_quantity` 和 `completion_note` 写回 `payload_json`，同时写入 `AgentDecision`、`AuditLogRecord` 和 `task_completed` trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/models.py`、`ecommerce_ops_agent/observability/audit.py`、`ecommerce_ops_agent/observability/trace.py`。

为什么这样设计：这是本地任务闭环，不代表系统自动向供应商采购，也不自动修改真实库存。

## agent cancel

用户看到什么：CLI 输出任务已取消。

系统内部做什么：`cancel_task` 找到指定 OpsTask，把状态改成 `cancelled`，把 `cancel_reason` 写回 `payload_json`，同时写入 `AgentDecision`、`AuditLogRecord` 和 `task_cancelled` trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/models.py`、`ecommerce_ops_agent/observability/audit.py`、`ecommerce_ops_agent/observability/trace.py`。

为什么这样设计：取消也是一种人工处理结果，应该保留原因，方便以后复盘 Agent 的建议质量。

## agent reject

用户看到什么：CLI 输出已拒绝指定 action，并显示拒绝原因。

系统内部做什么：`reject_action` 不执行工具，但会把拒绝结果写入 `AgentDecision` 表，并写入 `AuditLogRecord` 和 `action_rejected` trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/models.py`、`ecommerce_ops_agent/observability/audit.py`、`ecommerce_ops_agent/observability/trace.py`。

为什么这样设计：拒绝也是一种运营决策。记录拒绝原因后，后续可以复盘哪些建议经常被用户否决。

## agent explain

用户看到什么：CLI 输出指定 SKU 的库存证据、预计断货时间、补货周期、供应缺口、建议 action、建议补货量和建议供应商。如果已有 pending 补货任务，也会显示任务 ID。

系统内部做什么：系统读取同一份库存上下文，复用 detector、planner 和 guardrail 的结果，查询当前 SKU 是否已有 pending 补货任务，并从 `MemoryStore` 读取 SKU 业务备注，生成 `InventoryExplanation`。它只解释，不执行工具。补货量和供应商来自 Planner，不是 Explainer 自己重新计算。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/agent/explainer.py`、`ecommerce_ops_agent/agent/schemas.py`、`ecommerce_ops_agent/memory/store.py`、`ecommerce_ops_agent/cli.py`。

为什么这样设计：解释必须绑定真实 evidence，不能只输出笼统话术；同时保持 LLM 未接入时也能稳定运行。

可选 LLM：加 `--llm` 后，系统会先生成结构化解释，再把这些字段交给 LLM 润色文本。LLM 不能改变库存、销量、断货时间、供应缺口、建议补货量、供应商、已有任务状态、建议动作和审批状态。

## agent ask

用户看到什么：CLI 输出识别出的意图、相关 SKU 或 action，以及回答文本。

系统内部做什么：`IntentRouter` 用规则判断问题属于 SKU 解释、库存风险、动作建议还是运营报告，然后调用已有的 `explain_sku`、`run_tick` 或 `generate_report`。默认不调用 LLM。

涉及代码文件：`ecommerce_ops_agent/agent/intent_router.py`、`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/cli.py`。

为什么这样设计：先让 Agent 具备“可询问”的入口，但仍然复用已有确定性流程，避免大模型未接入前出现不稳定回答。

可选 LLM：加 `--llm` 后，LLM 只润色最终回答文本。意图路由和业务证据仍由本地代码生成。

## agent report

用户看到什么：CLI 输出本次扫描 SKU 数、告警数、高风险数、建议动作、建议补货量、供应商和待处理任务数量。

系统内部做什么：`generate_report` 复用 `run_tick` 的巡检结果，并查询 `OpsTask` 表统计 pending 任务，然后写入 `report_generated` trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：report 是一个轻量 monitor report（监控摘要），比 trace-summary 更接近运营视角。

可选 LLM：加 `--llm` 后，LLM 会把结构化摘要改写成更自然的运营报告，但不会改变统计数字。

## agent eval

用户看到什么：CLI 输出类似 `Eval: 1/1 passed, 0 failed`。

系统内部做什么：`run_evals` 为默认 case 创建临时数据库，seed demo 数据，运行 tick、explain、ask、report、reject、approve、tasks 和 complete，并检查是否命中 SKU-A high 风险、补货 action、供应商感知补货计划、结构化解释证据、业务记忆、报告摘要、拒绝记录和任务闭环。测试套件还覆盖了 `AgentRuntime` 和 FastAPI API 路由。

涉及代码文件：`ecommerce_ops_agent/evals/cases.py`、`ecommerce_ops_agent/evals/runner.py`、`ecommerce_ops_agent/app.py`。

为什么这样设计：eval 证明 Agent 不是只会输出文本，而是在固定场景下稳定地产生正确业务结果。

## agent trace-summary

用户看到什么：CLI 输出 trace 中各事件计数，以及最近一次 tick 的 alerts/actions 数量。

系统内部做什么：`summarize_trace` 读取 JSONL trace，统计 event_type 出现次数，并提取最新 `tick_finished` payload。

涉及代码文件：`ecommerce_ops_agent/observability/metrics.py`、`ecommerce_ops_agent/observability/trace.py`、`ecommerce_ops_agent/cli.py`。

为什么这样设计：trace summary 是最小监控面板，帮助运营和开发快速确认 Agent 做了什么、产生了多少风险和建议。

## API routes

API 是 Application Programming Interface（应用程序接口），这里指 FastAPI 提供的 HTTP 路由。它适合以后接前端或其他服务。

当前已实现路由：

```text
GET  /health
GET  /ready
POST /agent/run
POST /agent/runs
POST /agent/runs/trigger
GET  /agent/runs/latest
GET  /agent/inbox
GET  /agent/schedule
PUT  /agent/schedule
POST /agent/schedule/pause
POST /agent/schedule/resume
POST /agent/schedule/run-now
GET  /agent/worker/status
GET  /agent/worker/jobs
POST /agent/worker/jobs/{job_id}/retry
GET  /agent/runs/{run_id}
GET  /agent/runs/{run_id}/events
POST /agent/runs/{run_id}/approve
GET  /tasks
POST /tasks/{task_id}/complete
POST /tasks/{task_id}/cancel
```

API 内部做什么：

```text
POST /agent/run
  -> AgentShell.run
      -> GoalRouter.route
      -> AgentRuntime.start_run

POST /agent/runs
  -> AgentRuntime.start_run

POST /agent/runs/trigger
  -> AgentWorker.trigger_once

GET /ready
  -> 检查数据库是否可访问

GET /agent/runs/latest
  -> AgentRuntime.get_latest_run

GET /agent/inbox
  -> get_agent_inbox

GET /agent/schedule
  -> AgentScheduler.get_schedule

PUT /agent/schedule
  -> AgentScheduler.update_schedule

POST /agent/schedule/pause
  -> AgentScheduler.pause

POST /agent/schedule/resume
  -> AgentScheduler.resume

POST /agent/schedule/run-now
  -> AgentScheduler.run_now，再调用 AgentWorker.trigger_once

GET /agent/worker/status
  -> 读取最近一次 WorkerJobRecord 和最近 5 次 job

GET /agent/worker/jobs
  -> 读取最近 N 次 WorkerJobRecord

POST /agent/worker/jobs/{job_id}/retry
  -> AgentWorker.retry_failed_job

GET /agent/runs/{run_id}
  -> AgentRuntime.get_run

GET /agent/runs/{run_id}/events
  -> AgentRuntime.get_events

POST /agent/runs/{run_id}/approve
  -> AgentRuntime.approve_run，并写 AuditLogRecord

GET /tasks
  -> list_tasks

POST /tasks/{task_id}/complete
  -> complete_task，并写 AuditLogRecord

POST /tasks/{task_id}/cancel
  -> cancel_task，并写 AuditLogRecord
```

涉及代码文件：`ecommerce_ops_agent/api.py`、`ecommerce_ops_agent/agent/shell.py`、`ecommerce_ops_agent/agent/runtime.py`、`ecommerce_ops_agent/agent/scheduler.py`、`ecommerce_ops_agent/agent/worker.py`、`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/observability/audit.py`。

当前注意点：API 已有启动命令、自动化测试、本地 token 鉴权和审计日志。它仍然不是完整生产权限体系：还没有用户登录、角色权限、限流、HTTPS 部署配置和数据库迁移。
