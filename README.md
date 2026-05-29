# E-commerce Ops Agent

一个透明、可控、可评测的电商运营 Agent demo。当前版本聚焦库存和补货风险：生成 demo 数据，主动扫描库存风险，按销量、补货周期、安全库存、MOQ 和供应商库存计算补货建议，经过人工 approve 后写入任务记录，并支持查看、完成和取消本地任务。新版增加了 `AgentShell`（Agent 统一入口）、`GoalRouter`（目标路由器）、`AgentRuntime`、`AgentWorker`、`AgentScheduler`、`Inbox`、worker job 记录、运行锁、失败重试、API token 鉴权和审计日志，可以先接收一个自然语言目标，再判断当前能否执行，并把一次目标执行记录成可暂停、可恢复的 Agent run（Agent 运行）。

## 项目定位

这个项目不是聊天机器人，也不是完整 ERP。它是一个 workflow-first 的运营助理样例：业务流程由代码明确编排，LLM 只作为可选文本增强层，所有写操作都通过工具白名单、审批 gate 和 trace 记录控制。

现在有两类入口：

- CLI（命令行界面）：适合你在本机一步步试用。
- API（外部接口）：适合以后接前端、服务或其他自动化程序。

它们共享同一套 `AgentShell -> GoalRouter -> AgentRuntime` 链路，不是两套不同逻辑。

## 快速开始

```powershell
python -m pip install typer rich sqlmodel pydantic pyyaml fastapi uvicorn pytest
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli agent "检查库存并提出补货建议"
python -m ecommerce_ops_agent.cli status
python -m ecommerce_ops_agent.cli events
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli tasks
python -m ecommerce_ops_agent.cli complete TASK-ACT-RESTOCK-SKU-A --actual-quantity 200 --note "已向 SUP-1 下单"
```

默认配置在 `config/agent.yaml`。你可以创建本地私密配置 `config/agent.local.yaml`，这个文件已被 `.gitignore` 忽略，不会提交到 git。

如果想试新版后台触发链路：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli trigger
python -m ecommerce_ops_agent.cli inbox
python -m ecommerce_ops_agent.cli approve-latest
python -m ecommerce_ops_agent.cli inbox
```

## 命令列表

- `seed`: 初始化 SQLite demo 数据。
- `demo`: 一键初始化 demo 数据，并创建一次等待审批的 AgentRun。
- `agent GOAL`: 把自然语言目标交给 AgentShell，由 GoalRouter 判断能否执行，再创建 AgentRun。
- `status`: 查看最近一次 AgentRun；也可以传 RUN_ID 查看指定运行。
- `events`: 查看最近一次 AgentRun 的运行事件流；也可以传 RUN_ID 查看指定运行。
- `approve-latest`: 批准最近一次等待审批的 AgentRun 的第一个动作。
- `serve`: 启动本地 FastAPI server，供前端或其他服务调用；可加 `--with-worker` 同时启动后台调度器。
- `trigger`: 手动触发一次后台检查；如果已有待审批 AgentRun，默认跳过，避免重复建议。
- `inbox`: 查看当前等待审批的 AgentRun 和 pending OpsTask。
- `worker`: 启动后台工作器，按间隔自动触发检查；本地试用可传 `--max-cycles`。
- `retry-job JOB_ID`: 重试一个失败的 worker job（后台任务运行记录）。
- `tick`: 扫描库存风险，输出 alerts，并生成待审批 action proposals。
- `explain SKU`: 解释指定 SKU 的库存风险证据和建议动作。
- `ask QUESTION`: 用简单自然语言询问库存风险、SKU 解释、动作建议或运营报告。
- `report`: 生成一次库存风险、动作建议和待处理任务摘要。
- `run-goal GOAL`: 创建一次 AgentRun（Agent 运行），自动执行观察、检测、计划、安全检查，并在需要审批时暂停。
- `run-status RUN_ID`: 查看某次 AgentRun 的状态和每一步执行记录。
- `run-approve RUN_ID ACTION_ID`: 批准某次 AgentRun 里等待审批的动作，并恢复执行工具。
- `approve ACTION_ID`: 执行指定 action，目前会创建补货任务。
- `tasks`: 查看当前 OpsTask 运营任务。
- `complete TASK_ID`: 标记任务完成，并记录实际处理数量。
- `cancel TASK_ID`: 取消任务，并记录取消原因。
- `reject ACTION_ID`: 拒绝指定 action，并写入 trace 和 AgentDecision 决策历史。
- `eval`: 运行固定端到端评测场景。
- `trace-summary`: 汇总最近 trace 的事件和 tick 结果。
- `version`: 输出版本信息。

日常试用优先用简洁命令：

```text
seed -> agent "检查库存并提出补货建议" -> status -> events -> approve-latest -> tasks
```

后台触发试用优先用：

```text
seed -> trigger -> inbox -> approve-latest -> inbox
```

`demo` 仍然保留，适合一条命令完成 seed 和创建 Run。`run-goal`、`run-status`、`run-approve` 是更显式的调试入口，适合你想手动指定 run_id 和 action_id 时使用。

## API 路由

API 是 Application Programming Interface（应用程序接口）。当前 `ecommerce_ops_agent/api.py` 提供 `create_api_app(db_path, trace_path, api_token=None)`，用于创建 FastAPI app：

- `GET /health`: 健康检查。
- `GET /ready`: 就绪检查，会确认数据库可访问。
- `POST /agent/run`: 统一 Agent 入口，先经过 AgentShell 和 GoalRouter，再创建 AgentRun。
- `POST /agent/runs`: 创建一次 AgentRun。
- `POST /agent/runs/trigger`: 由 AgentWorker 触发一次后台检查。
- `GET /agent/runs/latest`: 查看最近一次 AgentRun。
- `GET /agent/inbox`: 查看等待审批 Run 和 pending 任务。
- `GET /agent/schedule`: 查看持久化调度状态。
- `PUT /agent/schedule`: 修改是否启用、检查间隔和默认目标。
- `POST /agent/schedule/pause`: 暂停后台调度。
- `POST /agent/schedule/resume`: 恢复后台调度。
- `POST /agent/schedule/run-now`: 立即触发一次调度运行。
- `GET /agent/worker/status`: 查看最近一次 worker job。
- `GET /agent/worker/jobs`: 查看最近 N 次 worker job。
- `POST /agent/worker/jobs/{job_id}/retry`: 重试一个失败的 worker job。
- `GET /agent/runs/{run_id}`: 查看一次 AgentRun 的状态和步骤。
- `GET /agent/runs/{run_id}/events`: 查看一次 AgentRun 的运行事件流。
- `POST /agent/runs/{run_id}/approve`: 批准某个动作并恢复 AgentRun。
- `GET /tasks`: 查看任务。
- `POST /tasks/{task_id}/complete`: 标记任务完成。
- `POST /tasks/{task_id}/cancel`: 标记任务取消。

本地启动 API：

```powershell
python -m ecommerce_ops_agent.cli serve
```

如果想让 API server 同时启动后台调度器：

```powershell
python -m ecommerce_ops_agent.cli serve --with-worker
```

如果配置了 `security.api_token` 或环境变量 `AGENT_API_TOKEN`，除 `/health` 外的 API 请求需要带请求头：

```text
X-Agent-Token: 你的 token
```

审批和任务处理请求还可以带：

```text
X-Agent-Actor: 操作者
X-Request-ID: 请求编号
```

这些信息会写入 `AuditLogRecord`（审计日志记录）。当前已经有本地 token 鉴权和审计日志，但还不是完整生产权限体系；直接开放公网前仍需要 HTTPS、用户身份、权限分级、限流和部署侧保护。

## 可选 LLM 配置

默认不启用 LLM（大语言模型）。不设置 API key 时，所有命令仍会走规则版。

推荐把 key 放在本地配置：

```yaml
# config/agent.local.yaml
llm:
  enabled: true
  model: "你要使用的模型"
  api_key: "你的 OpenAI API key"
```

也可以用环境变量：

```powershell
$env:OPENAI_API_KEY="你的 OpenAI API key"
$env:OPENAI_MODEL="你要使用的模型"
```

然后在支持的命令后加 `--llm`：

```powershell
python -m ecommerce_ops_agent.cli explain SKU-A --llm
python -m ecommerce_ops_agent.cli ask "SKU-A 为什么有风险？" --llm
python -m ecommerce_ops_agent.cli report --llm
```

也可以临时指定模型：

```powershell
python -m ecommerce_ops_agent.cli ask "SKU-A 为什么有风险？" --llm --llm-model <your-model>
```

LLM 只负责润色解释、问答和报告文本。库存风险判断、补货建议、审批要求和工具执行仍由确定性代码控制。

配置优先级：

```text
CLI 参数 > 环境变量 > config/agent.local.yaml > config/agent.yaml > 代码默认值
```

## 当前能力

- 使用 SQLite 和 SQLModel 保存通用电商 demo 数据。
- 通过 DataGateway 读取库存、供应商、补货策略和运输规则上下文。
- 使用 InventoryRiskDetector 发现 SKU 断货风险。
- 使用 RuleBasedPlanner 生成补货 action proposal，并计算建议补货量、供应商和供应商缺口。
- 使用 InventoryExplainer 输出 SKU 风险的结构化证据说明，并引用 memory 里的 SKU 业务备注。
- 使用规则版 IntentRouter 支持 `ask` 自然语言入口。
- 使用 `report` 输出当前风险、动作建议和待处理任务摘要。
- 使用 `tasks`、`complete` 和 `cancel` 支持本地任务闭环。
- `tick` 会识别已有 pending 补货任务，避免对同一个 SKU 重复生成补货建议。
- 使用 `AgentRuntime` 把一次目标执行拆成可记录步骤：观察库存、检测风险、生成计划、安全检查、等待审批、执行工具、记录结果。
- 使用 `AgentShell` 作为统一入口，先由 `GoalRouter` 判断目标是否属于当前支持的库存巡检，再调用 `AgentRuntime`。
- 使用状态机约束 AgentRun 状态迁移：`created -> running -> waiting_for_approval -> approved -> executing -> completed`。
- 使用 `AgentRunRecord` 和 `AgentRunStepRecord` 保存 Agent 运行状态和步骤历史。
- 使用运行事件流展示每一步事件，例如 `observe_inventory`、`detect_risk`、`plan_action`、`wait_for_approval`。
- 使用 `AgentWorker` 提供后台触发入口，默认有待审批 Run 时不重复创建新 Run。
- 使用 `Inbox` 汇总待审批 AgentRun 和 pending 任务。
- 使用 FastAPI 提供 `/agent/run`、`/agent/runs`、`/agent/runs/trigger`、`/agent/runs/latest`、`/agent/inbox`、`/agent/runs/{run_id}`、`/agent/runs/{run_id}/events`、`/agent/runs/{run_id}/approve` 和任务接口，方便后续接前端或服务。
- 可选接入 OpenAI Responses API，让 `explain`、`ask` 和 `report` 的文字更自然。
- 使用 GuardrailPolicy 强制高风险动作人工确认。
- 使用 ToolRegistry 执行白名单工具，当前只允许创建补货任务。
- 使用 JSONL trace、AgentDecision 和 eval runner 保留可审计、可评测记录。

## 不做什么

- 不连接真实公司数据库。
- 不复制真实客户、订单、供应商或内部敏感字段。
- 不执行真实采购、退款、取消订单等高风险动作。
- 不使用 LangGraph、Rivet、CrewAI、AutoGen 等大型编排框架。
- 不让 LLM 控制风险判断、补货数量、审批要求或工具执行。
- 不做真实采购执行、前端、完整 dashboard、MCP server 或向量数据库。
- 当前 API 提供应用对象和路由测试，不包含生产部署配置。

## 参考资料

- Anthropic Engineering: Building Effective Agents
- 本地 akashic-agent 参考：`D:\agent-reference`
- 公司 ORM 模型只作为结构参考：`D:\Revenuealot_Backend\app\models`
- 旧项目 PR Review Agent：`D:\mul-agent-PR`

更多设计说明见 [当前 Agent 框架图解说明](docs/current-agent-framework-cn.md)、[源码逐段导读](docs/source-code-walkthrough-cn.md)、[中文架构文档](docs/architecture-cn.md) 和 [工作流文档](docs/workflow-cn.md)。
