# 电商运营 Agent 架构说明

## 1. 这个 Agent 解决什么问题

当前版本解决一个具体运营问题：库存运营人员需要每天识别哪些 SKU 快断货、为什么危险、下一步应该创建什么任务，以及这些本地任务后来有没有被完成或取消。Agent 不直接采购，也不越过用户执行高风险动作，而是生成可审计的告警、补货建议、解释、报告、任务状态、Agent 运行步骤和人工决策记录。

## 2. 为什么当前不用 LangGraph / Rivet

当前流程短、边界清楚、风险点明确。直接引入大型 agent 编排框架会增加调试成本和隐式状态，不利于解释每一步为什么发生。现在先用普通 Python workflow 和轻量 AgentRuntime 保持透明，等订单、退款、自然语言路由和长期记忆复杂起来后，再评估是否需要 LangGraph、Rivet 或 MCP 包装。

## 3. workflow-first 是什么意思

workflow-first 指业务流程由代码控制，而不是让模型自由决定下一步。当前统一入口会先走 `AgentShell`（Agent 统一入口），再由 `GoalRouter`（目标路由器）判断这个目标是不是当前支持的库存巡检目标。旧的直接命令会走 `run_tick`：读取数据、检测风险、生成计划、检查 guardrail、写 trace。新版 `AgentRuntime` 会把同一条链路记录成一次 AgentRun：观察库存、检测风险、生成计划、检查安全护栏、等待审批、审批后恢复执行工具。当前 LLM 只接在解释、问答和报告文本层，不负责判断风险、生成补货数量、绕过审批或直接调用写工具。

## 4. Harness 有哪些组件

- CLI: `ecommerce_ops_agent/cli.py`，提供 `agent GOAL`、demo、status、events、trigger、inbox、approve-latest、serve、worker、retry-job 等简洁试用、后台触发、服务启动和失败重试命令；`serve --with-worker` 可以启动 API 的同时启动后台调度器。也保留 seed、tick、explain、ask、report、run-goal、run-status、run-approve、approve、tasks、complete、cancel、reject、eval、trace-summary 等显式调试命令。
- Agent Shell: `ecommerce_ops_agent/agent/shell.py`，作为统一 Agent 入口，先判断目标意图，再把支持的目标交给 Runtime。
- Agent Runtime: `ecommerce_ops_agent/agent/runtime.py`，把一次目标执行保存为可暂停、可恢复的 AgentRun。
- Agent Worker: `ecommerce_ops_agent/agent/worker.py`，按规则触发 AgentShell，默认已有待审批 Run 时跳过，避免重复生成建议，并记录 worker job、运行锁和失败重试关系。
- Agent Scheduler: `ecommerce_ops_agent/agent/scheduler.py`，保存调度状态，决定什么时候调用 AgentWorker。
- Inbox: `ecommerce_ops_agent/agent/inbox.py`，汇总等待审批的 AgentRun 和 pending OpsTask。
- API: `ecommerce_ops_agent/api.py`，提供 FastAPI 路由，让外部系统创建运行、查看运行、审批运行和处理任务。
- App workflow: `ecommerce_ops_agent/app.py`，串联主动扫描、解释、问答、报告和传统审批流程。
- Data layer: `ecommerce_ops_agent/data/`，定义 SQLite 模型、初始化和 demo seed。
- Memory: `memory/` 和 `ecommerce_ops_agent/memory/`，保存可编辑的业务背景。
- Observability: `ecommerce_ops_agent/observability/`，写入 JSONL trace、审计日志和汇总指标。

## 5. 核心组件职责

- DataGateway: 只读业务上下文入口，屏蔽 SQL 查询细节。
- AgentShell: 当前最外层 Agent 入口。它接收 goal（目标），调用 GoalRouter 判断是否支持，再把库存巡检目标交给 AgentRuntime。
- GoalRouter: 目标路由器。当前只支持库存巡检类目标，例如库存、补货、断货、SKU、巡检。其它目标会明确拒绝，避免把退款、订单等目标错误地跑成库存巡检。
- AgentRuntime: 当前真正接近 agent loop 的核心。它接收 goal（目标），按固定步骤观察、检测、计划、检查、暂停等待审批，并在人工批准后恢复执行工具。
- AgentWorker: 当前最小后台触发器。它可以由 CLI `trigger` 手动触发，也可以由 CLI `worker` 按间隔循环触发。它不直接执行工具，只调用 AgentShell 产生 AgentRun。每次触发会写 `WorkerJobRecord`，抢 `WorkerLockRecord`，失败后可通过 `retry-job` 或 API retry 创建新重试 job。
- AgentScheduler: 当前最小调度控制面。它读取 `AgentScheduleRecord`，如果 enabled=true 且 next_run_at 到期，就调用 `AgentWorker.trigger_once`。它也支持 pause、resume、run-now。
- Inbox: 当前最小待办中心。它回答“现在有哪些 Run 等人审批，哪些任务还 pending”。
- AgentScheduleRecord: Agent 调度记录，保存 enabled、interval_seconds、goal、next_run_at、last_run_at。
- WorkerJobRecord: worker job（后台任务运行记录），记录一次后台触发是 started、completed、skipped 还是 failed，以及是否由另一个失败 job 重试而来。
- WorkerLockRecord: worker lock（后台运行锁），避免同一个本地数据库里同时跑两次 worker 触发。
- AuditLogRecord: audit log（审计日志），记录谁通过 CLI 或 API 批准、拒绝、完成或取消了动作/任务。
- AgentRun state machine: 用状态机约束运行迁移，当前主路径是 `created -> running -> waiting_for_approval -> approved -> executing -> completed`。
- Runtime events: 把 `AgentRunStepRecord` 转成事件流，供 CLI `events` 和 API `/agent/runs/{run_id}/events` 展示。
- Simple CLI: `demo` 会自动准备数据并创建 AgentRun；`status` 默认查看最近一次运行；`approve-latest` 默认批准最近一次等待审批的动作；`retry-job` 可以重试失败的 worker job。
- AgentRunRecord: AgentRun（Agent 运行）的数据库记录，保存 run_id、goal、status 和 result_json。
- AgentRunStepRecord: AgentRun 的步骤记录，保存每一步的 step_name、status、summary 和 payload_json。
- Detector: 当前是 `InventoryRiskDetector`，把库存上下文转成 `Alert`。
- Planner: 当前是 `RuleBasedPlanner`，把 `Alert` 转成 `ActionProposal`。新版会根据日均销量、补货周期、安全库存、MOQ（最小起订量）和供应商库存计算建议补货量，并记录供应商缺口。
- IntentRouter: 当前是规则版 `IntentRouter`，把 `ask` 问题分发到解释、巡检、动作建议或报告。
- Explainer: 当前是 `InventoryExplainer`，把 SKU 库存、销量、断货时间、补货周期、业务记忆和 action proposal 组织成可读解释。
- LLM client: 当前是 `OpenAIResponsesClient`，可选调用 OpenAI Responses API 润色解释、问答和报告文本。
- LLM prompts: 把结构化证据转换成受控 prompt，明确要求模型不能新增证据、不能改变审批和执行结论。
- Guardrail: 检查 action 是否在白名单中，以及是否必须人工审批。
- ToolRegistry: 只执行注册过的工具，当前工具是创建补货 OpsTask。
- Task lifecycle: `list_tasks`、`complete_task`、`cancel_task` 负责本地任务查看、完成和取消。
- FastAPI API: 当前提供 `/health`、`/ready`、`/agent/run`、`/agent/runs`、`/agent/runs/trigger`、`/agent/runs/latest`、`/agent/inbox`、`/agent/schedule`、`/agent/schedule/pause`、`/agent/schedule/resume`、`/agent/schedule/run-now`、`/agent/worker/status`、`/agent/worker/jobs`、`/agent/worker/jobs/{job_id}/retry`、`/agent/runs/{run_id}`、`/agent/runs/{run_id}/events`、`/agent/runs/{run_id}/approve`、`/tasks`、`/tasks/{task_id}/complete`、`/tasks/{task_id}/cancel`。
- TraceLogger: 记录 tick、guardrail、approval、worker trigger 等运行事件，方便复盘。
- Audit logger: `record_audit_event` 会写结构化审计事件，包括 actor（操作者）、source（来源）、request_id（请求编号）和 target_ref（目标对象）。
- EvalRunner: 用固定 demo 场景验证 Agent 能发现风险、生成动作、解释原因、回答 ask、生成 report、记录 reject。

## 6. 当前 sandbox 怎么做

当前版本的 sandbox 是轻量控制：写操作必须经过明确入口。`approve ACTION_ID` 会通过 `ToolRegistry` 执行白名单工具并写入 `OpsTask`；`run-approve RUN_ID ACTION_ID` 和 `approve-latest` 会恢复暂停的 AgentRun 并执行白名单工具；`complete TASK_ID` 和 `cancel TASK_ID` 只更新本地任务状态并记录人工处理结果；`reject ACTION_ID` 只写 `AgentDecision`、审计日志和 trace，不执行工具。`tick`、`explain`、`ask`、`report`、`demo`、`status`、`events`、`trigger`、`inbox`、`worker`、`retry-job`、`run-goal`、`run-status` 和 schedule 配置接口不直接创建运营任务；只有 `/agent/schedule/run-now` 或到期调度触发出等待审批 Run 后，仍然要经过人工审批才会写 OpsTask。

API 层有本地 token 保护：配置 `security.api_token` 或环境变量 `AGENT_API_TOKEN` 后，除 `/health` 外的路由都要求请求头 `X-Agent-Token`。审批和任务处理 API 还会读取 `X-Agent-Actor` 和 `X-Request-ID`，写入审计日志。注意这只是本地生产基础，不等同于完整用户登录、角色权限和公网安全部署。

LLM 也在这个边界内：它只能改写人类可读文本。即使启用 `--llm`，结构化字段仍来自确定性代码，例如库存、日均销量、断货时间、供应缺口、建议补货量、供应商、已有任务状态、建议动作和审批状态。

## 7. LLM 配置

默认不启用 LLM。要启用，需要设置：

```text
OPENAI_API_KEY = OpenAI API key
OPENAI_MODEL = 要调用的模型
LLM_ENABLED = 可选；CLI 里也可以直接用 --llm
AGENT_API_TOKEN = API 本地 token；配置后除 /health 外都要带 X-Agent-Token
```

也可以把私密配置放在 `config/agent.local.yaml`，这个文件会被 `.gitignore` 忽略：

```yaml
llm:
  enabled: true
  model: "你要使用的模型"
  api_key: "你的 OpenAI API key"
security:
  api_token: "你的 Agent API token"
```

可提交的默认配置放在 `config/agent.yaml`，只保存非敏感默认值，例如数据库路径、trace 路径、memory 路径、LLM base URL 和超时时间。

配置优先级：

```text
CLI 参数 > 环境变量 > config/agent.local.yaml > config/agent.yaml > 代码默认值
```

支持 LLM 的命令：

```text
explain
ask
report
```

不支持 LLM 直接执行：

```text
approve
tasks
complete
cancel
reject
ToolRegistry
```

## 8. 后续扩展方向

- MCP: 把现有工具包装成 MCP server，但仍保留白名单和审批。
- API server: 当前已有 FastAPI app factory、`serve` 启动命令、本地 token 鉴权、ready 检查、schedule 控制接口和审计字段，后续可以补充前端调用示例、角色权限、限流和部署配置。
- Worker: 当前是单进程本地 worker，已有 job 记录、本地运行锁、失败重试入口和持久化调度状态；后续可以补生产队列、分布式锁和自动 retry 策略。
- Runtime policy: 让 `GoalRouter` 和 `AgentRuntime` 支持更多 goal 类型，而不是现在只跑库存巡检链路。
- Reflection: 读取 trace 和 eval 结果，生成候选 memory，先进入 `pending_memory.md`。
- 订单: 增加履约异常 detector 和订单上下文 gateway。
- 退款: 增加退款/退货风险 detector，但默认只建议、不执行。
- LLM: 后续可用于更强的意图路由和多轮问答，但仍不直接控制写工具。
