# 当前 Agent 框架图解说明

这份文档只解释当前版本已经实现的内容。它适合在完全不了解项目时阅读。

## 0. 先用一句话理解

当前 Agent（代理/运营助理程序）不是聊天机器人。它现在已经不只是一个 CLI（命令行界面）库存巡检工具，而是有了一个最小 AgentRuntime（Agent 运行时/调度核心）：

```text
准备假数据
  -> 把目标交给 AgentShell（Agent 统一入口）
  -> GoalRouter（目标路由器）判断目标是否支持
  -> 支持的库存巡检目标进入 AgentRuntime
  -> 扫描库存风险
  -> 解释某个商品为什么危险
  -> 用 ask 回答简单运营问题
  -> 生成运营摘要报告
  -> 可选用 LLM 润色解释、问答和报告文本
  -> run-goal 创建一次可追踪 AgentRun
  -> AgentRun 自动观察、检测、计划、检查安全护栏
  -> 如果需要审批，就暂停在 waiting_for_approval
  -> AgentWorker 可以手动或按间隔触发 AgentRun
  -> Inbox 汇总等待审批的 Run 和 pending 任务
  -> run-approve 批准后恢复执行工具
  -> 生成带供应商和数量计算的补货建议
  -> 等你批准
  -> 批准则写入本地任务记录，拒绝则写入决策历史
  -> 查看、完成或取消本地任务
  -> 留下运行记录和评测结果
```

它目前不连接真实公司数据库，也不会让 LLM（大语言模型）控制工具执行。
默认不接 LLM；只有你显式配置 `OPENAI_API_KEY`、`OPENAI_MODEL` 并加 `--llm` 时，才会调用 LLM 润色文本。

现在配置来源有两层：

```text
config/agent.yaml：默认配置，可以提交
config/agent.local.yaml：本机私密配置，已被 .gitignore 忽略，可以放 API key
```

现在入口也有两层：

```text
CLI（命令行界面）：你在终端里一步步试用。
API（外部接口）：后续前端或服务可以调用同一套 AgentShell 和 AgentRuntime。
```

## 1. 你会用到的命令

当前最方便的试用入口在 CLI（命令行界面）里：

```powershell
python -m ecommerce_ops_agent.cli demo
python -m ecommerce_ops_agent.cli agent "检查库存并提出补货建议"
python -m ecommerce_ops_agent.cli status
python -m ecommerce_ops_agent.cli events
python -m ecommerce_ops_agent.cli trigger
python -m ecommerce_ops_agent.cli inbox
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli tasks
python -m ecommerce_ops_agent.cli serve
```

如果你想看更细的调试入口，再用下面这些命令：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli tick
python -m ecommerce_ops_agent.cli explain SKU-A
python -m ecommerce_ops_agent.cli ask "SKU-A 为什么有风险？"
python -m ecommerce_ops_agent.cli report
python -m ecommerce_ops_agent.cli ask "SKU-A 为什么有风险？" --llm
python -m ecommerce_ops_agent.cli run-goal "检查库存并提出补货建议"
python -m ecommerce_ops_agent.cli run-status RUN-xxxxxxxxxxxx
python -m ecommerce_ops_agent.cli run-approve RUN-xxxxxxxxxxxx ACT-RESTOCK-SKU-A
python -m ecommerce_ops_agent.cli approve ACT-RESTOCK-SKU-A
python -m ecommerce_ops_agent.cli tasks
python -m ecommerce_ops_agent.cli complete TASK-ACT-RESTOCK-SKU-A --actual-quantity 200 --note "已向 SUP-1 下单"
python -m ecommerce_ops_agent.cli cancel TASK-ACT-RESTOCK-SKU-A --reason "供应商库存需要人工复核"
python -m ecommerce_ops_agent.cli reject ACT-RESTOCK-SKU-A --reason "先人工复核供应商库存"
python -m ecommerce_ops_agent.cli eval
python -m ecommerce_ops_agent.cli trace-summary
```

这些命令的关系是：

```text
demo（一键准备数据并创建 AgentRun）
  -> agent "检查库存并提出补货建议"（把目标交给 AgentShell）
  -> status（查看最近一次 AgentRun）
  -> events（查看最近一次 AgentRun 的事件流）
  -> approve-latest（批准最近一次待审批动作）
  -> tasks（查看任务）
  -> serve（可选：启动本地 API 服务）

后台触发链路：
seed（生成假数据）
  -> trigger（后台工作器触发一次检查）
  -> inbox（查看等待审批和待处理任务）
  -> approve-latest（批准最近一次待审批动作）
  -> inbox（再次查看待办变化）

调试链路：
seed（生成假数据）
  -> tick（传统巡检库存）
      -> explain SKU-A（解释某个商品）
      -> ask "SKU-A 为什么有风险？"（自然语言提问）
      -> report（生成运营摘要）
      -> run-goal（创建一次 AgentRun）
      -> run-status（查看 AgentRun 的步骤）
      -> run-approve（批准并恢复 AgentRun）
      -> approve ACT-RESTOCK-SKU-A（批准补货建议）
      -> tasks（查看任务）
      -> complete TASK-ACT-RESTOCK-SKU-A（标记完成）
      -> cancel TASK-ACT-RESTOCK-SKU-A（标记取消）
      -> reject ACT-RESTOCK-SKU-A（拒绝补货建议并记录原因）
  -> eval（自动评测）
  -> trace-summary（查看运行摘要）
```

## 2. 名词对照表

| 英文词 | 中文意思 | 在本项目里的作用 |
| --- | --- | --- |
| Agent | 代理/助理程序 | 主动扫描数据、发现问题、提出建议的程序 |
| CLI | 命令行界面 | 你在终端里输入命令使用 Agent 的入口 |
| SQLite | 本地轻量数据库 | 保存 demo（演示）数据和补货任务 |
| SKU | 商品编码 | 例如 `SKU-A`，表示一个具体商品 |
| Alert | 告警 | Agent 发现的问题，例如某个商品快断货 |
| ActionProposal | 动作建议 | Agent 建议做什么，例如创建补货任务 |
| MOQ | 最小起订量 | 供应商要求一次至少订多少件 |
| OpsTask | 运营任务 | 你批准后真正写入数据库的任务 |
| pending | 待处理 | 任务已创建，但还没完成或取消 |
| completed | 已完成 | 用户标记这个任务已经处理 |
| cancelled | 已取消 | 用户标记这个任务不再处理 |
| Trace | 运行记录 | 记录 Agent 每一步做了什么 |
| Eval | 自动评测 | 检查 Agent 是否按预期发现风险和生成建议 |
| Memory | 业务记忆 | 当前是 YAML/Markdown 文件，保存 SKU 备注等背景 |
| AgentRuntime | Agent 运行时/调度核心 | 把一次目标执行拆成步骤，并支持暂停和恢复 |
| AgentShell | Agent 统一入口 | 接收目标，先判断能不能执行，再调用运行时 |
| GoalRouter | 目标路由器 | 把目标分成当前支持或不支持的能力 |
| AgentRun | Agent 运行 | 一次目标执行记录，例如 `RUN-...` |
| AgentRunRecord | Agent 运行记录 | 保存 run_id、goal、status 和结果 JSON |
| AgentRunStepRecord | Agent 步骤记录 | 保存每一步名称、状态、摘要和 payload |
| AgentRunStatus | Agent 运行状态 | 用固定状态约束一次运行只能按合法顺序推进 |
| status_history | 状态历史 | 记录一次 AgentRun 从 created 到 completed 的状态变化 |
| events | 事件命令 | 默认查看最近一次 AgentRun 的运行事件流 |
| Runtime events | 运行事件流 | 把步骤记录转换成更像运行日志的事件列表 |
| AgentWorker | Agent 后台工作器 | 手动或按间隔触发 AgentRun，默认不重复创建等待审批 Run |
| AgentScheduler | Agent 调度器 | 读取持久化调度状态，决定什么时候自动触发 worker |
| AgentScheduleRecord | Agent 调度记录 | 保存 enabled、interval_seconds、goal、next_run_at、last_run_at |
| WorkerJobRecord | worker job 记录/后台任务运行记录 | 保存每次后台触发的 job_id、状态、失败原因、重试关系 |
| WorkerLockRecord | worker lock/后台运行锁 | 避免同一个本地数据库里两个 worker 同时触发 |
| retry-job | 重试失败后台任务 | 针对 failed worker job 创建新的 retry job |
| Inbox | 待处理中心 | 汇总等待审批的 AgentRun 和 pending 任务 |
| trigger | 触发命令 | 手动触发一次后台检查 |
| worker | 后台循环命令 | 按间隔自动触发检查，本地试用可加 `--max-cycles` |
| inbox | 待处理命令 | 查看当前需要人工处理的事项 |
| demo | 演示命令 | 一键 seed 并创建一次 AgentRun |
| status | 状态命令 | 默认查看最近一次 AgentRun |
| serve | 服务启动命令 | 启动本地 FastAPI API server |
| serve --with-worker | 服务+后台调度 | 启动 API server 的同时启动 AgentScheduler |
| approve-latest | 批准最近动作 | 默认批准最近一次待审批动作 |
| IntentRouter | 意图路由器 | 把 `ask` 问题分到解释、风险、动作建议或报告 |
| Report | 运营报告 | 汇总当前风险、建议动作和待处理任务 |
| AgentDecision | Agent 决策记录 | 记录用户拒绝等人工决策 |
| API | 外部接口 | 当前用 FastAPI 暴露 AgentRun 和任务接口 |
| FastAPI | Python Web API 框架 | 用来创建 HTTP 路由 |
| API token | API 访问令牌 | 配置后请求要带 `X-Agent-Token` |
| actor | 操作者 | API/CLI 里记录是谁批准、拒绝、完成或取消 |
| request_id | 请求编号 | 外部系统传入的请求追踪编号 |
| AuditLogRecord | 审计日志记录 | 保存 actor、source、action、target_ref 和 request_id |
| LLM | 大语言模型 | 可选文本增强层，不负责决策和执行 |
| OpenAIResponsesClient | OpenAI Responses API 客户端 | 可选调用 LLM 润色文本 |
| Prompt | 提示词 | 告诉 LLM 只能基于结构化证据改写文字 |
| Config | 配置 | `config/agent.yaml` 和 `config/agent.local.yaml` |

## 3. 总体组件图

```text
用户输入命令或 API 请求
  |
  v
CLI（命令行入口） / API（外部接口）
  |
  +--> AgentShell（Agent 统一入口：agent 命令和 /agent/run 使用）
  |      |
  |      +--> GoalRouter（目标路由器：判断目标是否是库存巡检）
  |      +--> AgentRuntime（Agent 运行时：创建可暂停、可恢复的 AgentRun）
  |
  +--> AgentRuntime（Agent 运行时：run-goal 和旧 API run 使用）
  |      |
  |      +--> AgentRunStatus（运行状态机：约束状态变化）
  |      +--> DataGateway（数据网关：读取库存上下文）
  |      +--> Detector（检测器：判断是否有库存风险）
  |      +--> Planner（计划器：把风险变成动作建议）
  |      +--> Guardrail（安全护栏：判断是否需要审批）
  |      +--> ToolRegistry（工具注册表：审批后执行白名单工具）
  |      +--> Runtime Events（运行事件流：给 events 命令和 API 查看）
  |
  +--> AgentWorker（后台工作器：trigger/worker/API trigger 使用）
  |      |
  |      +--> WorkerJobRecord（后台任务运行记录：记录 started/completed/skipped/failed）
  |      +--> WorkerLockRecord（运行锁：避免同一时间重复触发）
  |      +--> Inbox（待处理中心：检查是否已有等待审批 Run）
  |      +--> AgentShell（统一入口：先判断目标，再创建 AgentRun）
  |      +--> retry-job（失败 job 可手动重试）
  |
  +--> AgentScheduler（调度器：serve --with-worker / schedule API 使用）
  |      |
  |      +--> AgentScheduleRecord（调度状态：enabled/interval/next_run_at）
  |      +--> AgentWorker（到期或 run-now 时触发一次）
  |
  +--> App Workflow（应用工作流：tick/explain/ask/report/approve 使用）
         |
         +--> IntentRouter（意图路由器：判断 ask 问题要走哪个能力）
         +--> DataGateway（数据网关：读取数据库里的业务上下文）
         +--> Detector（检测器：判断是否有库存风险）
         +--> Planner（计划器：把风险变成动作建议）
         +--> Explainer（解释器：把证据组织成人能看懂的话）
         +--> Guardrail（安全护栏：判断动作是否允许、是否需要审批）
         +--> ToolRegistry（工具注册表：只执行白名单里的工具）
         +--> AuditLogRecord（审计日志：记录人工写操作）
         +--> MemoryStore（业务记忆读取器：读取 SKU 备注、策略背景）
         +--> LLM Client（大语言模型客户端：可选润色文字，不做决策）
         +--> TraceLogger（运行记录器：写入 JSONL 运行日志）
         +--> EvalRunner（评测器：验证结果是否符合预期）
```

注意：不是每个命令都会调用所有组件。比如 `tick` 不会调用 `ToolRegistry`（工具注册表），因为 `tick` 只提建议，不执行任务。`run-goal` 会创建运行记录，但也不会执行工具；只有 `run-approve` 才会恢复运行并执行工具。

## 4. 文件和组件对应关系

| 组件 | 中文解释 | 主要文件 |
| --- | --- | --- |
| CLI | 命令行入口 | `ecommerce_ops_agent/cli.py` |
| API | 外部接口 | `ecommerce_ops_agent/api.py` |
| AgentShell | Agent 统一入口 | `ecommerce_ops_agent/agent/shell.py` |
| GoalRouter | 目标路由器 | `ecommerce_ops_agent/agent/shell.py` |
| AgentRuntime | Agent 运行时/调度核心 | `ecommerce_ops_agent/agent/runtime.py` |
| AgentScheduler | Agent 调度器 | `ecommerce_ops_agent/agent/scheduler.py` |
| AgentWorker | Agent 后台工作器 | `ecommerce_ops_agent/agent/worker.py` |
| Inbox | 待处理中心 | `ecommerce_ops_agent/agent/inbox.py` |
| App Workflow | 应用工作流/调度中心 | `ecommerce_ops_agent/app.py` |
| Data Models | 数据模型 | `ecommerce_ops_agent/data/models.py` |
| Database | 数据库初始化和连接 | `ecommerce_ops_agent/data/database.py` |
| Seed | 假数据生成 | `ecommerce_ops_agent/data/seed.py` |
| DataGateway | 数据网关 | `ecommerce_ops_agent/gateway/data_gateway.py` |
| Detector | 库存风险检测器 | `ecommerce_ops_agent/detectors/inventory_risk.py` |
| Planner | 动作建议生成器 | `ecommerce_ops_agent/agent/planner.py` |
| IntentRouter | 意图路由器 | `ecommerce_ops_agent/agent/intent_router.py` |
| Explainer | 风险解释器 | `ecommerce_ops_agent/agent/explainer.py` |
| Guardrail | 安全护栏 | `ecommerce_ops_agent/guardrails/policy.py` |
| ToolRegistry | 工具注册表 | `ecommerce_ops_agent/tools/registry.py` |
| Tool | 具体执行工具 | `ecommerce_ops_agent/tools/ops_tasks.py` |
| TraceLogger | 运行记录器 | `ecommerce_ops_agent/observability/trace.py` |
| Audit Logger | 审计日志写入器 | `ecommerce_ops_agent/observability/audit.py` |
| Metrics | 运行摘要统计 | `ecommerce_ops_agent/observability/metrics.py` |
| EvalRunner | 自动评测器 | `ecommerce_ops_agent/evals/runner.py` |
| MemoryStore | 业务记忆读取器 | `ecommerce_ops_agent/memory/store.py` |
| LLM Client | 大语言模型客户端 | `ecommerce_ops_agent/llm/client.py` |
| LLM Prompts | 大语言模型提示词 | `ecommerce_ops_agent/llm/prompts.py` |

## 5. 命令 1：seed（生成假数据）

你输入：

```powershell
python -m ecommerce_ops_agent.cli seed
```

内部顺序：

```text
CLI（命令行入口）
  -> seed_demo_data（生成演示数据）
      -> init_db（初始化数据库表）
      -> 写入 Product（商品）
      -> 写入 InventorySnapshot（库存快照）
      -> 写入 Supplier（供应商）
      -> 写入 ReorderPolicy（补货策略）
      -> 写入 TransitRule（运输规则）
```

结果：

```text
data/ecommerce_agent.db
```

这个文件是 SQLite（本地轻量数据库）。里面有 `SKU-A`、`SKU-B`、`SKU-C` 等 demo（演示）数据。

## 6. 命令 2：demo（最简单试用入口）

你输入：

```powershell
python -m ecommerce_ops_agent.cli demo
```

内部顺序：

```text
CLI（命令行入口）
  -> seed_demo_data（如果还没数据，就生成演示数据）
  -> AgentRuntime.start_run（创建一次 AgentRun）
      -> observe_inventory（观察库存）
      -> detect_risk（检测风险）
      -> plan_action（生成动作建议）
      -> check_guardrail（安全护栏检查）
      -> wait_for_approval（等待审批）
  -> CLI 打印 Run、Status、Actions 和步骤表
```

你可以把 `demo` 理解成：

```text
seed + run-goal 的合并版。
```

它的目的不是隐藏系统逻辑，而是让你先跑通流程，不用一开始就复制一堆编号。

## 7. 命令 3：agent（统一 Agent 入口）

你输入：

```powershell
python -m ecommerce_ops_agent.cli agent "检查库存并提出补货建议"
```

内部顺序：

```text
CLI（命令行入口）
  -> AgentShell.run（Agent 统一入口）
      -> GoalRouter.route（目标路由器）
          -> 判断目标里是否有“库存、补货、断货、SKU、巡检”
          -> 返回 intent = inventory_check
      -> AgentRuntime.start_run（创建一次 AgentRun）
          -> observe_inventory（观察库存）
          -> detect_risk（检测风险）
          -> plan_action（生成动作建议）
          -> check_guardrail（安全护栏检查）
          -> wait_for_approval（等待审批）
  -> CLI 打印 Route、Run、Status、Actions 和步骤表
```

你可以把它理解成：

```text
agent 命令 = 先把目标交给 Agent，再由 Agent 决定当前能不能做。
```

当前它只支持库存巡检目标。如果你输入“帮我处理退款”，GoalRouter 会返回 unsupported（不支持），AgentShell 会报错，并且不会创建 AgentRun。这样做的目的是避免把不支持的目标错误地跑进库存流程。

## 8. 命令 4：tick（巡检库存）

你输入：

```powershell
python -m ecommerce_ops_agent.cli tick
```

内部顺序：

```text
CLI（命令行入口）
  -> run_tick（运行一次库存巡检）
      -> TraceLogger.write("tick_started")（记录巡检开始）
      -> DataGateway.load_inventory_context（读取库存上下文）
      -> InventoryRiskDetector.detect（检测库存风险）
  -> RuleBasedPlanner.plan（生成动作建议）
      -> GuardrailPolicy.check（检查动作是否安全、是否需要审批）
      -> TraceLogger.write("guardrail_checked")（记录安全检查）
      -> TraceLogger.write("tick_finished")（记录巡检结束）
  -> CLI 打印摘要、告警表格、动作建议表格
```

图解：

```text
数据库里的库存数据
  |
  v
DataGateway（读取数据）
  |
  v
Detector（判断风险）
  |
  v
Alert（告警）
  |
  v
Planner（生成建议）
  |
  v
ActionProposal（动作建议）
  |
  v
Guardrail（安全护栏）
  |
  v
只返回待审批建议，不写任务
```

重要点：

```text
tick 只读数据、生成建议、写 trace。
tick 不会创建补货任务。
新版 Planner 会计算建议补货量、供应商、MOQ 和供应商库存缺口。
如果某个 SKU 已经有 pending 补货任务，tick 不会重复生成同一个补货建议。
```

SKU-A 的补货量现在这样算：

```text
补货周期 = 供应商交期 7 天 + 运输 7 天 + 备货 2 天 = 16 天
安全库存 = 7 天
目标覆盖天数 = 16 + 7 = 23 天
目标库存 = 日均销量 10 * 23 = 230 件
当前可用库存 = 20 件
原始补货缺口 = 230 - 20 = 210 件
SUP-1 的 MOQ = 50 件，所以取整后是 250 件
SUP-1 当前只有 200 件，所以最终建议补货 200 件
仍有 10 件供应缺口，需要人工审批时确认
```

## 9. 命令 5：status / events / approve-latest（简洁版查看和继续运行）

你输入：

```powershell
python -m ecommerce_ops_agent.cli status
```

内部顺序：

```text
CLI（命令行入口）
  -> 找到最近一次 AgentRunRecord
  -> AgentRuntime.get_run（读取运行状态和步骤）
  -> CLI 打印步骤表
```

你再输入：

```powershell
python -m ecommerce_ops_agent.cli events
```

内部顺序：

```text
CLI（命令行入口）
  -> 找到最近一次 AgentRunRecord
  -> AgentRuntime.get_events（读取运行事件流）
  -> 把 AgentRunStepRecord 转成事件表
  -> CLI 打印 Event、Status、Summary
```

`status` 和 `events` 的区别：

```text
status = 看这次运行现在是什么状态、有哪些 action、有哪些 step。
events = 像看运行日志一样，看 observe_inventory、detect_risk、plan_action 等事件顺序。
```

你再输入：

```powershell
python -m ecommerce_ops_agent.cli approve-latest
```

内部顺序：

```text
CLI（命令行入口）
  -> 找到最近一次 waiting_for_approval 的 AgentRunRecord
  -> 读取这次运行里的第一个 action_id
  -> AgentRuntime.approve_run（批准并恢复运行）
      -> ToolRegistry.execute（执行白名单工具）
      -> create_restock_task（创建补货任务）
      -> record_result（记录结果）
  -> CLI 打印 completed 状态
```

为什么这两个命令更适合试用？

```text
因为你不需要手动复制 RUN_ID。
也不需要手动复制 ACT-RESTOCK-SKU-A。
events 也不需要复制 RUN_ID，默认看最近一次运行。
```

但它不是自动采购：

```text
approve-latest 仍然是你主动输入的批准命令。
系统不会自己越过审批。
```

## 10. 命令 6：run-goal / run-status / run-approve（一次真正的 AgentRun）

这三个命令是新版最重要的变化。

它们可以理解成：

```text
run-goal = 创建一次 Agent 运行
run-status = 查看这次运行走到了哪一步
run-approve = 批准某个动作，并让这次运行继续往下走
```

这一版还给 AgentRun 加了状态机（state machine，状态流转规则）：

```text
created（已创建）
  -> running（运行中）
  -> waiting_for_approval（等待审批）
  -> approved（已批准）
  -> executing（执行工具中）
  -> completed（已完成）
```

如果工具执行失败，`executing` 会进入 `failed`（失败）。
如果以后做取消能力，`waiting_for_approval` 可以进入 `cancelled`（已取消）。

状态机会防止这种错误：

```text
completed（已完成） -> executing（再次执行）
```

也就是说，已经完成的 Run 不应该被重复执行。

你输入：

```powershell
python -m ecommerce_ops_agent.cli run-goal "检查库存并提出补货建议"
```

内部顺序：

```text
CLI（命令行入口）
  -> AgentRuntime.start_run（开始一次 AgentRun）
      -> 保存 AgentRunRecord（运行总记录）
      -> observe_inventory（观察库存）
      -> detect_risk（检测风险）
      -> plan_action（生成动作建议）
      -> check_guardrail（安全护栏检查）
      -> wait_for_approval（暂停等待人工审批）
```

图解：

```text
Goal（目标）
  |
  v
AgentRuntime（运行时）
  |
  v
AgentRunRecord（保存这次运行）
  |
  v
AgentRunStepRecord（逐步保存执行步骤）
  |
  v
waiting_for_approval（等待人工审批）
```

例如 `run-goal` 会生成：

```text
Run: RUN-xxxxxxxxxxxx
Goal: 检查库存并提出补货建议
Status: waiting_for_approval
Actions: ACT-RESTOCK-SKU-A
```

这时它还没有创建补货任务。它只是把建议保存到这次运行的结果里，并暂停。

你再输入：

```powershell
python -m ecommerce_ops_agent.cli run-status RUN-xxxxxxxxxxxx
```

内部顺序：

```text
CLI
  -> AgentRuntime.get_run
      -> 读取 AgentRunRecord
      -> 读取 AgentRunStepRecord
      -> 返回这次运行的状态和步骤表
```

你最后输入：

```powershell
python -m ecommerce_ops_agent.cli run-approve RUN-xxxxxxxxxxxx ACT-RESTOCK-SKU-A
```

内部顺序：

```text
CLI
  -> AgentRuntime.approve_run
      -> 找到之前暂停的 RUN
      -> 从 result_json 里找到 ACT-RESTOCK-SKU-A
      -> ToolRegistry.execute（执行白名单工具）
      -> create_restock_task（创建补货任务）
      -> 追加 execute_tool 步骤
      -> 追加 record_result 步骤
      -> 把 RUN 状态改成 completed
```

重点：

```text
run-goal 不执行写工具。
run-approve 才执行写工具。
run-status 可以随时查看这次 AgentRun 的步骤。
```

这就是当前版本从“命令行模拟”往“真正 Agent 运行时”迈出的一步。

## 11. 命令 7：explain SKU-A（解释某个商品）

你输入：

```powershell
python -m ecommerce_ops_agent.cli explain SKU-A
```

内部顺序：

```text
CLI（命令行入口）
  -> explain_sku（解释一个 SKU）
      -> DataGateway.load_inventory_context（读取库存上下文）
      -> InventoryExplainer.explain（生成结构化解释）
          -> InventoryRiskDetector.detect（复用风险检测结果）
          -> RuleBasedPlanner.plan（复用动作建议结果）
          -> GuardrailPolicy.check（复用审批判断）
      -> TraceLogger.write("sku_explained")（记录解释事件）
  -> CLI 打印库存、销量、断货时间、补货周期、供应缺口和建议动作
```

图解：

```text
SKU-A
  |
  v
读取库存和销量
  |
  v
计算还能卖几天
  |
  v
计算补货需要几天
  |
  v
计算供应缺口
  |
  v
输出解释和建议动作
```

例子：

```text
当前可用库存: 20
日均销量: 10
预计断货时间: 2.0 天
补货预计需要: 16 天
供应缺口: 14.0 天
建议动作: ACT-RESTOCK-SKU-A
建议补货量: 200
建议供应商: SUP-1（Demo Supplier One）
供应商库存不足: 仍缺 10 件
需要审批: 是
```

重要点：

```text
explain 只解释，不执行。
explain 不会创建任务。
```

## 12. 命令 8：approve（批准建议）

你输入：

```powershell
python -m ecommerce_ops_agent.cli approve ACT-RESTOCK-SKU-A
```

内部顺序：

```text
CLI（命令行入口）
  -> approve_action（批准动作）
      -> run_tick（重新生成当前可用动作建议）
      -> 找到 ACT-RESTOCK-SKU-A
      -> ToolRegistry.execute（执行白名单工具）
          -> create_restock_task（创建补货任务）
              -> 写入 OpsTask（运营任务表）
      -> TraceLogger.write("action_approved")（记录批准事件）
  -> CLI 打印已创建任务
```

图解：

```text
ActionProposal（动作建议）
  |
  v
你手动 approve（批准）
  |
  v
ToolRegistry（工具注册表：确认工具已注册）
  |
  v
create_restock_task（创建补货任务工具）
  |
  v
OpsTask（运营任务，写入数据库）
```

重要点：

```text
approve 是当前主要写操作。
只有 approve 会创建补货任务。
```

## 13. 命令 9：tasks / complete / cancel（任务闭环）

你输入：

```powershell
python -m ecommerce_ops_agent.cli tasks
python -m ecommerce_ops_agent.cli complete TASK-ACT-RESTOCK-SKU-A --actual-quantity 200 --note "已向 SUP-1 下单"
python -m ecommerce_ops_agent.cli cancel TASK-ACT-RESTOCK-SKU-A --reason "供应商库存需要人工复核"
```

内部顺序：

```text
tasks
  -> list_tasks（查询 OpsTask 表）
  -> CLI 打印任务 ID、SKU、状态、补货量、供应商

complete
  -> complete_task（找到任务）
  -> status 改成 completed
  -> payload_json 写入 actual_quantity 和 completion_note
  -> AgentDecision 写入 task_completed
  -> trace 写入 task_completed

cancel
  -> cancel_task（找到任务）
  -> status 改成 cancelled
  -> payload_json 写入 cancel_reason
  -> AgentDecision 写入 task_cancelled
  -> trace 写入 task_cancelled
```

重要点：

```text
complete/cancel 是本地任务状态处理。
它不代表系统自动采购。
它也不会自动修改真实库存。
```

## 14. 命令 10：eval（自动评测）

你输入：

```powershell
python -m ecommerce_ops_agent.cli eval
```

内部顺序：

```text
CLI（命令行入口）
  -> run_evals（运行评测）
      -> 创建临时数据库
      -> seed_demo_data（生成假数据）
      -> run_tick（巡检库存）
      -> explain_sku（解释 SKU）
      -> ask / report（问答和摘要）
      -> reject_action（记录拒绝）
      -> approve_action（创建任务）
      -> list_tasks（查看任务）
      -> complete_task（完成任务）
      -> 检查是否识别 SKU-A 高风险
      -> 检查是否生成补货建议
      -> 检查解释是否包含关键证据
      -> 检查任务闭环是否正常
  -> CLI 打印通过数量
```

它的作用：

```text
确认 Agent 不是只会打印文字。
它必须真的发现风险、生成建议、解释证据，并能创建和完成本地任务。
```

## 15. 命令 11：trace-summary（查看运行摘要）

你输入：

```powershell
python -m ecommerce_ops_agent.cli trace-summary
```

内部顺序：

```text
CLI（命令行入口）
  -> summarize_trace（汇总运行记录）
      -> 读取 .traces/latest.jsonl
      -> 统计 tick_started（巡检开始）
      -> 统计 guardrail_checked（安全检查）
      -> 统计 sku_explained（SKU 解释）
      -> 统计 action_approved（动作批准）
      -> 读取最近一次 alerts/actions 数量
  -> CLI 打印摘要
```

Trace（运行记录）的作用：

```text
以后出问题时，可以回看 Agent 做过什么。
```

## 15. API（外部接口）当前怎么用

API 是 Application Programming Interface（应用程序接口）。这里用 FastAPI（Python Web API 框架）定义路由。

当前代码里有：

```text
create_api_app(db_path, trace_path)
```

意思是：

```text
给我数据库路径 db_path。
给我运行记录路径 trace_path。
我返回一个 FastAPI app（接口应用）。
```

当前路由：

```text
GET  /health
POST /agent/run
POST /agent/runs
POST /agent/runs/trigger
GET  /agent/runs/latest
GET  /agent/inbox
GET  /agent/runs/{run_id}
GET  /agent/runs/{run_id}/events
POST /agent/runs/{run_id}/approve
GET  /tasks
POST /tasks/{task_id}/complete
POST /tasks/{task_id}/cancel
```

图解：

```text
前端或其他服务
  |
  v
API route（接口路由）
  |
  v
AgentShell / AgentRuntime / app.py 任务函数
  |
  v
数据库和 trace
```

当前注意点：

```text
API 已有代码和测试。
现在已经可以用 serve 命令启动本地 API server。
现在已有本地 API token 鉴权、ready 检查和审计日志字段。
但还没有完整用户登录、角色权限、限流、HTTPS 部署配置和数据库迁移。
所以它现在适合本地开发、测试和后续接前端，不适合直接裸露到公网。
```

启动方式：

```powershell
python -m ecommerce_ops_agent.cli serve
```

默认地址：

```text
http://127.0.0.1:8000
```

## 16. 当前调度方式

当前没有复杂调度框架。

也就是说，没有 LangGraph（大型 Agent 编排框架）、没有生产级后台队列、没有分布式定时器。
当前有一个本地 `worker` 命令，可以按间隔触发检查；同时有 `AgentScheduler` 读取数据库里的 `AgentScheduleRecord`，让 API 可以暂停、恢复、立即触发和查看调度状态。`WorkerJobRecord` 会记录每次后台触发，`WorkerLockRecord` 避免本地并发触发，`retry-job` 让失败 job 可以被手动重试。

当前调度方式分两条：

```text
传统命令：
你输入 tick / explain / approve / tasks 等命令
  -> CLI 调用 app.py 里的一个函数
  -> app.py 按固定顺序调用各组件
  -> 返回结果
  -> 命令结束

新版 AgentRun：
你输入 agent "检查库存并提出补货建议"
  -> CLI 调用 AgentShell.run
  -> GoalRouter 判断目标是 inventory_check
  -> AgentShell 调用 AgentRuntime.start_run
  -> AgentRuntime 保存 Run 和 Step
  -> AgentRuntime 按状态机推进 created -> running -> waiting_for_approval
  -> 如果需要审批，就暂停
  -> 你输入 status 或 events 查看运行
  -> 你输入 run-approve
  -> AgentRuntime 按状态机推进 approved -> executing -> completed
  -> AgentRuntime 恢复执行 ToolRegistry
  -> Run 状态变成 completed

后台 AgentWorker：
你输入 trigger 或启动 worker
  -> AgentWorker 先写 WorkerJobRecord
  -> AgentWorker 抢 WorkerLockRecord
  -> 如果锁已存在，就跳过，避免并发触发
  -> 如果已有 waiting_for_approval 的 Run，就跳过，避免重复建议
  -> 如果没有等待审批 Run，就调用 AgentShell.run
  -> AgentShell 再调用 AgentRuntime.start_run
  -> 新 Run 进入 waiting_for_approval 或 completed
  -> job 最后记录为 completed/skipped/failed

持久化 AgentScheduler：
你输入 serve --with-worker，或调用 /agent/schedule/run-now
  -> AgentScheduler 读取 AgentScheduleRecord
  -> enabled=false 时不自动触发
  -> enabled=true 且 next_run_at 到期时，调用 AgentWorker.trigger_once
  -> 触发后更新 last_run_at 和 next_run_at

API 服务：
你输入 serve
  -> CLI 调用 create_api_app
  -> uvicorn 启动 FastAPI server
  -> 如果配置了 API token，请求要带 X-Agent-Token
  -> 前端或其他服务可以调用 /ready、/agent/run、/agent/runs、/events、/approve、/tasks、/agent/schedule、/agent/worker/status
```

对应关系：

| 你输入的命令 | 调用的主函数 | 作用 |
| --- | --- | --- |
| `seed` | `seed_demo_data` | 生成假数据 |
| `demo` | `seed_demo_data` + `AgentRuntime.start_run` | 一键准备数据并创建 AgentRun |
| `agent GOAL` | `AgentShell.run` | 把目标交给 Agent，先路由再创建 AgentRun |
| `status` | `AgentRuntime.get_run` | 查看最近一次或指定 AgentRun |
| `events` | `AgentRuntime.get_events` | 查看最近一次或指定 AgentRun 的事件流 |
| `trigger` | `AgentWorker.trigger_once` | 手动触发一次后台检查 |
| `inbox` | `get_agent_inbox` | 查看等待审批 Run 和 pending 任务 |
| `worker` | `AgentWorker.trigger_once` 循环 | 按间隔自动触发检查 |
| `retry-job JOB_ID` | `AgentWorker.retry_failed_job` | 重试一个 failed worker job |
| `serve --with-worker` | `AgentScheduler.run_loop` | 启动 API server 的同时启动后台调度 |
| `approve-latest` | `AgentRuntime.approve_run` | 批准最近一次待审批动作 |
| `serve` | `create_api_app` + `uvicorn.run` | 启动本地 API server |
| `tick` | `run_tick` | 巡检库存 |
| `explain SKU-A` | `explain_sku` | 解释某个 SKU |
| `run-goal GOAL` | `AgentRuntime.start_run` | 创建一次可追踪 AgentRun |
| `run-status RUN_ID` | `AgentRuntime.get_run` | 查看一次 AgentRun 的状态和步骤 |
| `run-approve RUN_ID ACTION_ID` | `AgentRuntime.approve_run` | 批准动作并恢复 AgentRun |
| `approve ACTION_ID` | `approve_action` | 执行批准的动作 |
| `tasks` | `list_tasks` | 查看本地任务 |
| `complete TASK_ID` | `complete_task` | 标记任务完成 |
| `cancel TASK_ID` | `cancel_task` | 标记任务取消 |
| `eval` | `run_evals` | 自动评测 |
| `trace-summary` | `summarize_trace` | 汇总运行记录 |

## 17. 哪些步骤只读，哪些步骤会写数据

| 操作 | 是否写数据库 | 写什么 |
| --- | --- | --- |
| `seed` | 会 | 写 demo（演示）商品、库存、供应商、策略 |
| `demo` | 会 | 如果没数据就写 demo 数据，并写 AgentRunRecord 和 AgentRunStepRecord |
| `status` | 不会 | 只读取最近一次或指定 AgentRun |
| `events` | 不会 | 只读取 AgentRunStepRecord 并转成事件流 |
| `trigger` | 会 | 写 WorkerJobRecord；拿到锁且没有等待审批 Run 时，会写 AgentRunRecord 和 AgentRunStepRecord |
| `inbox` | 不会 | 只读取等待审批 Run 和 pending 任务 |
| `worker` | 会 | 每轮写 WorkerJobRecord；可能写 AgentRunRecord 和 AgentRunStepRecord |
| `retry-job` | 会 | 为 failed worker job 写一条新的 retry WorkerJobRecord，可能创建 AgentRun |
| `serve --with-worker` | 会 | 启动时会写或更新 AgentScheduleRecord；到期后可能写 WorkerJobRecord 和 AgentRunRecord |
| `approve-latest` | 会 | 更新最近一次 waiting AgentRun，创建 OpsTask，并写 AuditLogRecord |
| `serve` | 不会主动写业务数据 | 只是启动 API server；收到创建 Run、审批、重试或任务处理请求时才会写 |
| `tick` | 不会写业务任务 | 只写 trace（运行记录） |
| `explain` | 不会写业务任务 | 只写 trace（运行记录） |
| `run-goal` | 会 | 写 AgentRunRecord 和 AgentRunStepRecord，不创建 OpsTask |
| `run-status` | 不会 | 只读取 AgentRunRecord 和 AgentRunStepRecord |
| `run-approve` | 会 | 更新 AgentRun，写 AgentRunStepRecord，创建 OpsTask，并写 AuditLogRecord |
| `approve` | 会 | 写 OpsTask（运营补货任务），并写 AuditLogRecord |
| `tasks` | 不会 | 只读取 OpsTask |
| `complete` | 会 | 更新 OpsTask 状态，写 AgentDecision、AuditLogRecord 和 trace |
| `cancel` | 会 | 更新 OpsTask 状态，写 AgentDecision、AuditLogRecord 和 trace |
| `eval` | 会写临时目录 | 写临时数据库和 trace，用于测试 |
| `trace-summary` | 不会 | 只读取 trace |

## 18. 当前 Agent 为什么安全

安全点在于：

```text
Detector（检测器）只能发现问题
Planner（计划器）只能生成建议
Explainer（解释器）只能解释
Guardrail（安全护栏）会要求审批
AgentRuntime（运行时）会在需要审批时暂停
AgentWorker（后台工作器）发现已有等待审批 Run 时默认跳过，避免重复建议
WorkerLockRecord（运行锁）避免本地并发触发
WorkerJobRecord（后台任务记录）保留 completed/skipped/failed 结果
AgentRunStatus（运行状态机）会防止非法跳步和重复执行
ToolRegistry（工具注册表）只允许执行白名单工具
approve/run-approve（批准）才会真正写入任务
complete/cancel 只处理本地任务状态，不调用真实采购系统
AuditLogRecord（审计日志）记录是谁从哪里做了写操作
API token（接口访问令牌）保护除 /health 外的 API 路由
```

所以当前 Agent 不能自己采购，不能自己退款，也不能直接改真实业务系统。

## 19. 当前版本不是哪些东西

当前版本不是：

```text
不是聊天机器人
不是接了大模型的智能客服
不是完整 ERP（企业资源计划系统）
不是真实采购系统
不是退款系统
不是前端 dashboard（仪表盘）
不是 MCP server（模型上下文协议服务）
```

当前版本是：

```text
本地库存巡检 Agent（代理/运营助理程序）
带最小 AgentRuntime（运行时）和 FastAPI（外部接口）
```

## 20. 最推荐的学习顺序

如果你想理解它，建议按这个顺序跑：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli demo
python -m ecommerce_ops_agent.cli status
python -m ecommerce_ops_agent.cli events
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli tasks
```

如果你想理解后台触发，接着跑：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli trigger
python -m ecommerce_ops_agent.cli inbox
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli inbox
```

每一步对应的理解重点：

```text
seed：数据从哪里来
demo：如何一键创建 AgentRun
status：如何查看最近一次运行步骤
events：如何像日志一样查看运行事件
approve-latest：什么时候才会恢复执行并写任务
tasks：approve 后任务保存在哪里
```

如果你要看更细的传统和调试链路，再跑：

```powershell
python -m ecommerce_ops_agent.cli run-goal "检查库存并提出补货建议"
python -m ecommerce_ops_agent.cli run-status RUN-xxxxxxxxxxxx
python -m ecommerce_ops_agent.cli run-approve RUN-xxxxxxxxxxxx ACT-RESTOCK-SKU-A
python -m ecommerce_ops_agent.cli complete TASK-ACT-RESTOCK-SKU-A --actual-quantity 200 --note "已向 SUP-1 下单"
python -m ecommerce_ops_agent.cli tick
python -m ecommerce_ops_agent.cli explain SKU-A
python -m ecommerce_ops_agent.cli trace-summary
python -m ecommerce_ops_agent.cli eval
python -m ecommerce_ops_agent.cli serve
```

更细链路的理解重点：

```text
run-goal：Agent 如何创建一次可追踪运行
run-status：如何查看运行步骤
run-approve：什么时候才会恢复执行并写任务
complete：任务如何从 pending 变成 completed
tick：传统巡检命令如何发现问题
explain：Agent 如何解释问题
trace-summary：如何回看运行过程
eval：如何证明它没坏
serve：如何把当前能力暴露成本地 API
```

## 21. 最推荐的源码阅读顺序

不要从 `models.py` 或测试文件开始读。先按“命令入口 -> 主流程 -> 组件”的顺序读：

```text
第 1 步：ecommerce_ops_agent/cli.py
  只看每个命令调用了哪个函数。

第 2 步：ecommerce_ops_agent/agent/shell.py
  重点看 AgentShell、GoalRouter，理解目标怎么先被路由。

第 3 步：ecommerce_ops_agent/agent/runtime.py
  重点看 AgentRunStatus、start_run、get_run、get_events、approve_run，理解一次 AgentRun 怎么暂停和恢复。

第 4 步：ecommerce_ops_agent/agent/worker.py
  重点看 trigger_once、retry_failed_job，理解后台触发、job 记录、运行锁和失败重试。

第 5 步：ecommerce_ops_agent/agent/scheduler.py
  重点看 get_schedule、pause、resume、run_now、run_due_once，理解调度状态怎么控制 worker。

第 6 步：ecommerce_ops_agent/agent/inbox.py
  重点看 get_agent_inbox，理解待处理中心怎么汇总 Run 和任务。

第 7 步：ecommerce_ops_agent/app.py
  重点看 run_tick、explain_sku、approve_action、list_tasks、complete_task、cancel_task。

第 8 步：ecommerce_ops_agent/api.py
  理解外部接口怎么调用 AgentShell、AgentRuntime 和任务函数。

第 9 步：ecommerce_ops_agent/gateway/data_gateway.py
  理解 InventoryContext（库存上下文）从哪里来。

第 10 步：ecommerce_ops_agent/detectors/inventory_risk.py
  理解怎么计算“还能卖几天”和“补货要几天”。

第 11 步：ecommerce_ops_agent/agent/planner.py
  理解告警怎么变成补货建议。

第 12 步：ecommerce_ops_agent/guardrails/policy.py
  理解为什么建议不能直接执行，为什么需要人工审批。

第 13 步：ecommerce_ops_agent/agent/explainer.py
  理解 explain SKU-A 的解释文字怎么从证据拼出来。

第 14 步：ecommerce_ops_agent/tools/registry.py
  理解工具白名单。

第 15 步：ecommerce_ops_agent/tools/ops_tasks.py
  理解 approve 后真正写数据库的位置。
```

第一轮阅读时先跳过：

```text
tests/
evals/
observability/
memory/
docs/superpowers/
```

等你能说清楚 `demo -> status -> approve-latest -> tasks` 和 `seed -> trigger -> inbox -> approve-latest` 这两条链路后，再回来看 `run-goal -> run-status -> run-approve`、`tick -> explain -> approve`、测试、评测、运行记录和记忆文件。
