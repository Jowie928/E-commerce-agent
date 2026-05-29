# 源码逐段导读：按代码逻辑看懂当前 Agent

这份文档按你更容易读懂的方式写：

```text
先说这段代码可以理解成什么
再贴关键代码
然后解释变量是什么意思
最后说它在 Agent 流程里负责哪一步
```

Agent 是智能体，这里先理解成“按固定流程替你巡检库存、提出建议、等待你批准后再执行的程序”。

当前版本还不是自由聊天机器人。它现在是一个本地命令行 + API 雏形的 Agent，主流程分两条。

第一条是新版 AgentRun（Agent 运行）链路：

```text
seed 初始化数据
  -> demo 一键准备数据并创建 AgentRun
  -> run-goal 创建一次 AgentRun
  -> status 查看最近一次 AgentRun
  -> events 查看最近一次 AgentRun 的运行事件
  -> trigger 由 AgentWorker 触发一次后台检查
  -> AgentWorker 也先走 AgentShell，再进入 AgentRuntime
  -> inbox 查看等待审批 Run 和 pending 任务
  -> AgentRuntime 观察库存、检测风险、生成计划、检查安全护栏
  -> 如果需要人工审批，就暂停在 waiting_for_approval
  -> run-status 查看每一步记录
  -> approve-latest 自动批准最近一次待审批动作
  -> run-approve 批准动作并恢复执行工具
  -> ToolRegistry 执行白名单工具
  -> OpsTask 写入补货任务
  -> serve 启动本地 API 服务，给前端或其他服务调用
  -> worker 可以按间隔循环触发检查
  -> serve --with-worker 启动 API 服务时也启动 AgentScheduler
  -> /agent/schedule 可以查看、暂停、恢复、立即触发调度
  -> worker 每次触发会写 WorkerJobRecord，并用 WorkerLockRecord 防并发
  -> retry-job 可以重试 failed worker job
  -> approve/complete/cancel/reject 会写 AuditLogRecord 审计日志
```

第二条是传统命令链路：

```text
seed 初始化数据
  -> tick 巡检库存风险
  -> explain 解释某个 SKU 为什么有风险
  -> ask 用简单自然语言询问风险、解释、建议或报告
  -> report 生成运营摘要
  -> 可选 LLM 润色 explain/ask/report 的文字
  -> approve 批准某个动作建议
  -> tasks 查看本地运营任务
  -> complete 标记任务完成
  -> cancel 标记任务取消
  -> reject 拒绝某个动作建议并记录原因
  -> ToolRegistry 执行白名单工具
  -> OpsTask 写入补货任务
```

本文里反复出现的英文词，先按下面这样理解：

```text
Agent = 智能体，这里指按流程巡检、建议、等待审批、执行工具的程序
CLI = Command Line Interface，命令行界面
SKU = Stock Keeping Unit，库存单位，这里就是商品编码
context = 上下文，做判断所需的一整包背景数据
trace = 运行记录，用来回看 Agent 做过哪些步骤
AgentShell = Agent 统一入口，先接收目标，再决定走哪条能力
GoalRouter = 目标路由器，把目标分到支持或不支持的能力
Detector = 检测器，负责发现风险
Planner = 计划器，负责把风险变成动作建议
Guardrail = 安全护栏，负责拦截不安全动作、要求人工审批
ActionProposal = 动作建议，还没有执行
ToolRegistry = 工具注册表，只允许执行白名单里的工具
OpsTask = 运营任务，approve 后真正写入数据库的任务
AgentRuntime = Agent 运行时/调度核心，把一次目标执行拆成步骤
AgentRun = Agent 运行，一次带 run_id 的目标执行记录
AgentRunRecord = Agent 运行记录，保存 run_id、goal、status 和结果 JSON
AgentRunStepRecord = Agent 步骤记录，保存每一步名称、状态、摘要和 payload
AgentRunStatus = Agent 运行状态，用固定状态约束一次 Run 只能按合法顺序推进
status_history = 状态历史，记录 created、running、waiting_for_approval 等状态变化
events = 事件命令，查看一次 AgentRun 的运行事件流
Runtime events = 运行事件流，把步骤记录转换成更像日志的事件列表
AgentWorker = Agent 后台工作器，负责触发 AgentShell
AgentScheduler = Agent 调度器，负责根据数据库里的调度状态触发 AgentWorker
AgentScheduleRecord = Agent 调度记录，保存 enabled、interval_seconds、goal、next_run_at、last_run_at
WorkerJobRecord = worker job 记录，保存后台触发的状态、失败原因和重试关系
WorkerLockRecord = worker lock，后台运行锁，避免本地并发触发
retry-job = 重试命令，针对 failed worker job 创建新的 retry job
Inbox = 待处理中心，汇总等待审批 Run 和 pending 任务
trigger = 触发命令，手动让 AgentWorker 检查一次
worker = 后台循环命令，按间隔自动触发检查
inbox = 待处理命令，查看需要人工处理的事项
demo = 演示命令，一键 seed 并创建一次 AgentRun
status = 状态命令，默认查看最近一次 AgentRun
serve = 服务启动命令，启动本地 FastAPI API server
approve-latest = 批准最近动作，默认批准最近一次待审批动作
API = Application Programming Interface，应用程序接口，给前端或其他服务调用
FastAPI = Python Web API 框架，用来定义 HTTP 路由
API token = API 访问令牌，配置后请求要带 X-Agent-Token
actor = 操作者，记录是谁做了审批或任务处理
request_id = 请求编号，用来串起外部系统的一次请求
AuditLogRecord = 审计日志记录，保存 actor、source、action、target_ref、request_id
pending = 待处理，任务已经创建，但还没有完成或取消
completed = 已完成，用户标记任务已经处理
cancelled = 已取消，用户标记任务不再处理
IntentRouter = 意图路由器，把 ask 问题分到已有能力
OpsReport = 运营摘要，汇总风险、建议和待处理任务
AgentDecision = Agent 决策记录，保存 reject 等人工决策
LLM = Large Language Model，大语言模型
LLM Client = 大语言模型客户端，当前用于可选调用 OpenAI Responses API
Prompt = 提示词，告诉 LLM 只能基于已有证据改写文字
Config = 配置，控制数据库、trace、memory 和 LLM 参数
eval = evaluation，评测，用固定样例检查 Agent 是否按预期工作
```

第一轮建议只看下面这些文件，不要一开始就跳去测试和底层数据库模型。

注意：本文正文按项目迭代顺序写，所以 `shell.py`、`runtime.py` 和 `api.py` 在后面。你的实际阅读顺序可以先读第 1、2 节，再跳到 `shell.py`、第 13、14 节，然后回到第 3 节。

```text
1. 第 1 节 config.py：配置怎么加载
2. 第 2 节 cli.py：命令从哪里进来
3. 新增 shell.py：AgentShell 怎么先判断目标，再调用 AgentRuntime
4. 第 13 节 runtime.py：AgentRun 怎么创建、暂停、恢复、输出事件
5. 第 14 节 api.py：API 怎么调用 AgentShell 和 AgentRuntime，serve 怎么启动服务，token 和审计字段怎么传
6. 第 15 节 scheduler.py / worker.py / inbox.py：调度器、后台触发、job 记录、运行锁、失败重试和待处理中心怎么工作
7. 第 3 节 app.py：传统命令的主调度怎么串起来
8. 第 4 节 schemas.py：Agent 内部传递的数据对象
9. 第 5 节 data_gateway.py：数据库数据怎么整理成上下文
10. 第 6 节 inventory_risk.py：风险告警怎么产生
11. 第 7 节 planner.py：告警怎么变成动作建议
12. 第 8 节 intent_router.py：ask 问题怎么分流到已有能力
13. 第 9 节 llm/client.py 和 llm/prompts.py：LLM 怎么被限制在文本层
14. 第 10 节 policy.py：为什么动作必须人工审批
15. 第 11 节 explainer.py：解释器怎么把结果翻译成人话
16. 第 12 节 registry.py / ops_tasks.py：approve 后怎么真正写任务
```

---

## 1. `config.py`：配置从这里加载

文件路径：

```text
ecommerce_ops_agent/config.py
```

配置文件可以理解成：

```text
把常用参数从命令里拿出来，集中放到 YAML 文件里。
```

当前有两个配置文件：

```text
config/agent.yaml = 默认配置，可以提交到 git
config/agent.local.yaml = 本机私密配置，已被 .gitignore 忽略，可以放 API key 和 API token
```

### 配置优先级

```text
CLI 参数 > 环境变量 > config/agent.local.yaml > config/agent.yaml > 代码默认值
```

意思是：

```text
如果你在命令里传了 --db-path，就用命令里的。
如果没传命令参数，但设置了环境变量，就用环境变量。
如果环境变量也没有，就看 agent.local.yaml。
如果本地配置也没有，就看 agent.yaml。
最后才用代码默认值。
```

### `AgentConfig`

```python
class AgentConfig:
    database: DatabaseSettings
    trace: TraceSettings
    memory: MemorySettings
    llm: LLMSettings
    worker: WorkerSettings
    security: SecuritySettings
```

意思是：

```text
AgentConfig 是总配置对象。
它把数据库、trace、memory、LLM、worker 和安全配置都放在一起。
```

字段含义：

```text
database.path = SQLite 数据库路径
trace.path = JSONL 运行记录路径
memory.path = 业务记忆目录
llm.enabled = 是否默认启用 LLM
llm.api_key = LLM API key，可以写在 agent.local.yaml
llm.model = LLM 模型名
llm.base_url = OpenAI API 地址
llm.timeout_seconds = 请求超时时间
worker.interval_seconds = 后台工作器检查间隔秒数
worker.goal = 后台工作器默认触发目标
security.api_token = API 本地访问令牌，配置后请求要带 X-Agent-Token
```

### `load_agent_config`

```python
load_agent_config(config_path, local_config_path)
```

意思是：

```text
读取默认配置。
再读取本地私密配置。
再读取环境变量覆盖。
最后返回一个 AgentConfig。
```

为什么 API key 和 API token 可以放 `agent.local.yaml`？

```text
因为 config/agent.local.yaml 已经写进 .gitignore。
它只留在你本机，不会被 git 提交。
```

一句话总结 `config.py`：

```text
config.py = Agent 的配置入口。
它让你不用每次命令都写 db_path、trace_path、memory_dir、LLM model、API key 和 API token。
```

---

## 2. `cli.py`：命令从这里进入

文件路径：

```text
ecommerce_ops_agent/cli.py
```

CLI 是 Command Line Interface（命令行界面）。你在终端里输入的 `agent`、`demo`、`status`、`events`、`trigger`、`inbox`、`worker`、`retry-job`、`approve-latest`、`serve`、`serve --with-worker`、`seed`、`tick`、`explain`、`approve`、`tasks`、`complete`、`cancel`，都会先进入这个文件。

一句话理解：

```text
cli.py 不负责做业务判断。
它负责接收命令、调用 app.py、把结果打印给人看。
```

### 第 12-13 行：创建命令行应用和输出对象

```python
app = typer.Typer(help="E-commerce Ops Agent CLI")
console = Console()
```

意思是：

```text
app 是 Typer（命令行库）创建出来的命令行应用。
console 是 Rich（终端美化库）创建出来的输出工具。
```

这里的 `app` 后面会收集所有命令：

```text
version
seed
demo
agent
status
events
trigger
inbox
worker
retry-job
approve-latest
serve
serve --with-worker
tick
approve
tasks
complete
cancel
reject
ask
report
explain
eval
trace-summary
```

你可以把它理解成：

```text
app = 命令菜单
@app.command() = 往菜单里注册一个命令
```

### 第 16-20 行：保留命令组模式

```python
@app.callback()
def main() -> None:
    pass
```

意思是：

```text
这个函数本身不做事。
它的作用是告诉 Typer：这个程序是一个“命令组”，不是单个命令。
```

为什么要这样写？

```text
如果没有这个空 callback（回调函数），Typer 可能把应用折叠成单命令模式。
那 version 这类子命令就可能表现不稳定。
```

这里你只要记住：

```text
main 不是业务逻辑。
它只是让 CLI 命令结构保持稳定。
```

### 第 28-32 行：`seed` 初始化 demo 数据

```python
@app.command()
def seed(db_path: Path = Path("data/ecommerce_agent.db")) -> None:
    seed_demo_data(db_path)
    typer.echo(f"Seeded demo data into {db_path}")
```

意思是：

```text
当你输入 seed 命令时，就会运行这个 seed 函数。
```

参数含义：

```text
db_path = SQLite（本地轻量数据库）的文件路径
默认值 = data/ecommerce_agent.db
```

调用顺序：

```text
用户输入 seed
  -> cli.py 的 seed 函数
  -> seed_demo_data(db_path)
  -> 创建 demo 商品、库存、供应商、补货策略
```

这一步会不会写数据库？

```text
会。
seed 是初始化数据，必须写入本地 SQLite 数据库。
```

你可以理解成：

```text
seed = 给 Agent 准备一套演示业务数据
```

### 新版简洁命令：`agent` / `demo` / `status` / `events` / `trigger` / `inbox` / `approve-latest` / `serve`

这几个命令可以理解成：

```text
agent = 把目标交给 AgentShell，先路由再创建 AgentRun
demo = 一键准备数据，并创建一次 AgentRun
status = 查看最近一次 AgentRun 的当前状态
events = 查看最近一次 AgentRun 的运行事件
trigger = 后台工作器手动触发一次检查
inbox = 查看等待审批 Run 和 pending 任务
approve-latest = 批准最近一次等待审批的动作
serve = 启动本地 API server
```

它们的设计目标是：

```text
让你试用时不用手动复制 RUN_ID 和 ACTION_ID。
复杂调试时再用 run-goal、run-status、run-approve。
```

#### `demo`

```python
seed_demo_data(db_path)
run = AgentRuntime(db_path=db_path, trace_path=trace_path).start_run(goal=goal)
```

意思是：

```text
先确保 demo 数据存在。
再让 AgentRuntime 开始一次运行。
最后把这次 Run 打印出来。
```

#### `agent`

```python
result = AgentShell(db_path=db_path, trace_path=trace_path).run(goal)
```

意思是：

```text
把用户输入的 goal 交给 AgentShell。
AgentShell 会先用 GoalRouter 判断目标是否支持。
支持时才会创建 AgentRun。
```

#### `status`

```python
run_id = run_id or _latest_run_id(db_path)
run = AgentRuntime(db_path=db_path, trace_path=trace_path).get_run(run_id)
```

意思是：

```text
如果你没传 run_id，就自动找最近一次 AgentRun。
然后调用 get_run，读取状态、动作建议和步骤。
```

#### `events`

```python
run_id = run_id or _latest_run_id(db_path)
run_events = AgentRuntime(db_path=db_path, trace_path=trace_path).get_events(run_id)
```

意思是：

```text
如果你没传 run_id，就自动找最近一次 AgentRun。
然后调用 get_events，把步骤记录转换成事件列表。
```

`status` 和 `events` 的区别：

```text
status 更像“状态页”：当前是什么状态，有哪些 action。
events 更像“运行日志”：按顺序看 observe_inventory、detect_risk、plan_action。
```

#### `trigger`

```python
result = AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once(
    goal=config.worker.goal,
    force=force,
)
```

意思是：

```text
创建 AgentWorker。
让它触发一次后台检查。
goal 来自配置文件 worker.goal。
```

重点：

```text
trigger 不会直接执行补货工具。
它只会创建 AgentRun。
如果已有 waiting_for_approval 的 Run，默认跳过，避免重复建议。
```

#### `inbox`

```python
_print_inbox(get_agent_inbox(db_path))
```

意思是：

```text
读取当前待处理中心。
打印等待审批的 Run 和 pending 任务。
```

你可以把 `inbox` 理解成：

```text
现在有哪些事情等我处理？
```

#### `approve-latest`

```python
run_id = run_id or _latest_run_id(db_path, status="waiting_for_approval")
run = runtime.get_run(run_id)
approved = runtime.approve_run(run_id=run_id, action_id=run.action_ids[0])
```

意思是：

```text
自动找到最近一次等待审批的 Run。
自动取这次 Run 里的第一个动作建议。
然后调用 approve_run，让 AgentRuntime 恢复执行工具。
```

#### `serve`

```python
api_app = create_api_app(
    db_path=db_path,
    trace_path=trace_path,
    api_token=config.security.api_token,
)
_run_api_server(api_app, host=host, port=port)
```

意思是：

```text
先创建 FastAPI app。
再用 uvicorn 启动本地 API server。
```

默认地址是：

```text
http://127.0.0.1:8000
```

注意：

```text
serve 只是启动服务。
它本身不扫描库存、不创建任务。
只有外部请求调用 /agent/run、/agent/runs 或 /approve 时，才会触发 AgentShell 或 AgentRuntime 写数据。
```

### 第 35-43 行：`tick` 触发一次库存巡检

```python
@app.command()
def tick(
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    result = run_tick(db_path=db_path, trace_path=trace_path)
```

意思是：

```text
当你输入 tick 命令时，CLI 会调用 app.py 里的 run_tick。
```

参数含义：

```text
db_path = 从哪个数据库读取库存数据
trace_path = trace（运行记录）写到哪里
result = run_tick 返回的巡检结果
```

这里的 trace 是运行记录，JSONL 是“一行一个 JSON 对象”的日志格式。

整体流程：

```text
用户输入 tick
  -> cli.py 的 tick 函数
  -> app.py 的 run_tick
  -> DataGateway 读数据
  -> Detector 生成告警
  -> Planner 生成动作建议
  -> Guardrail 判断是否允许展示
  -> 返回 TickResult
  -> CLI 打印结果
```

这一步会不会创建补货任务？

```text
不会。
tick 只巡检，只提出建议。
真正创建任务必须等 approve。
```

### 第 44-59 行：打印 tick 摘要和告警表

```python
console.print(
    f"Scanned {result.summary.scanned_skus} SKU(s), "
    f"found {result.summary.alerts} alert(s), "
    f"{result.summary.high_risk_alerts} high risk, "
    f"generated {result.summary.actions} action proposal(s)."
)
```

这一段是在打印摘要。

变量含义：

```text
result.summary.scanned_skus = 扫描了多少个 SKU
result.summary.alerts = 发现了多少条告警
result.summary.high_risk_alerts = 其中多少条是高风险
result.summary.actions = 生成了多少条动作建议
```

这里的 SKU 是 Stock Keeping Unit（库存单位），在项目里可以理解成“商品编码”，例如 `SKU-A`。

后面这段：

```python
for alert in result.alerts:
    table.add_row(alert.alert_id, alert.severity, alert.target_ref, alert.reason)
```

意思是：

```text
把每一条 Alert（告警）打印成表格一行。
```

每行显示：

```text
alert_id = 告警编号
severity = 风险等级
target_ref = 哪个 SKU 有问题
reason = 为什么有问题
```

### 第 61-76 行：打印动作建议表

```python
if result.actions:
    action_table = Table(title="Action Proposals")
    for action in result.actions:
        action_table.add_row(
            action.action_id,
            action.action_type,
            action.target_ref,
            "required" if action.requires_approval else "not required",
        )
```

意思是：

```text
如果 run_tick 生成了动作建议，就把建议打印出来。
```

这里的 Action Proposal 是“动作建议”，不是“已经执行的动作”。

每个 action 里面有：

```text
action_id = 动作编号，例如 ACT-RESTOCK-SKU-A
action_type = 动作类型，例如 create_restock_task
target_ref = 目标 SKU，例如 SKU-A
requires_approval = 是否需要人工审批
```

重点：

```text
tick 只是展示 action。
tick 不会执行 action。
```

### 第 79-88 行：`approve` 批准动作

```python
@app.command()
def approve(
    action_id: str,
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    result = approve_action(db_path=db_path, trace_path=trace_path, action_id=action_id)
    console.print(result.message)
```

意思是：

```text
当你输入 approve ACT-RESTOCK-SKU-A 时，
CLI 会调用 app.py 里的 approve_action。
```

参数含义：

```text
action_id = 你要批准的动作编号
db_path = 数据库路径
trace_path = 运行记录路径
result = 工具执行结果
```

这一步会不会写数据库？

```text
会。
approve 是当前版本真正触发补货任务写入的入口。
```

你可以这样记：

```text
tick = 只建议
approve = 你批准后才执行
```

### 第 97-124 行：`explain` 解释某个 SKU

```python
@app.command()
def explain(
    sku: str,
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    explanation = explain_sku(db_path=db_path, trace_path=trace_path, sku=sku)
```

意思是：

```text
当你输入 explain SKU-A 时，
CLI 会调用 app.py 的 explain_sku，
然后把解释对象打印出来。
```

参数含义：

```text
sku = 商品编码，例如 SKU-A
db_path = 数据库路径
trace_path = 运行记录路径
explanation = InventoryExplanation（库存解释对象）
```

后面打印的字段：

```text
available_stock = 当前可用库存
on_hand = 平台仓现货库存
in_transit = 在途库存
daily_sales = 日均销量
days_until_stockout = 预计几天后断货
lead_time_days = 补货预计需要几天
risk_gap_days = 供应缺口
recommended_action_id = 建议动作编号
requires_approval = 是否需要审批
```

这一步会不会写数据库？

```text
不会。
explain 只读数据，只写 trace，不创建任务。
```

一句话总结 `cli.py`：

```text
cli.py = 命令入口和打印层。
它不做库存判断，也不直接写补货任务。
真正的 Agent 流程在 app.py。
```

---

## 3. `app.py`：Agent 主调度中心

文件路径：

```text
ecommerce_ops_agent/app.py
```

这个文件可以理解成 Agent 的“流程编排器”。

它不关心怎么把表格打印漂亮，也不关心数据库表具体怎么查。它负责把各个组件按顺序串起来。

整体结构：

```text
run_tick = 巡检库存风险
approve_action = 执行被批准的动作
explain_sku = 解释某个 SKU 的风险原因
list_tasks = 查看本地任务
complete_task = 标记任务完成
cancel_task = 标记任务取消
```

### 第 15-18 行：`TickResult` 是 tick 的返回结果

```python
class TickResult(BaseModel):
    alerts: list[Alert]
    actions: list[ActionProposal]
    summary: TickSummary
```

意思是：

```text
run_tick 不是随便返回一堆字典。
它返回一个结构化对象 TickResult。
```

里面有三块：

```text
alerts = Alert（告警）列表
actions = ActionProposal（动作建议）列表
summary = TickSummary（巡检摘要）
```

为什么要这样做？

```text
CLI 可以稳定打印这些字段。
测试可以稳定检查这些字段。
以后前端也可以直接展示这些字段。
```

### 第 21 行：`run_tick` 是巡检主入口

```python
def run_tick(db_path: Path, trace_path: Path) -> TickResult:
```

意思是：

```text
给我数据库路径 db_path
给我运行记录路径 trace_path
我返回一次库存巡检结果 TickResult
```

这个函数就是当前 Agent 的主链路。

整体流程：

```text
1. 创建 TraceLogger（运行记录器）
2. DataGateway 读取库存上下文
3. InventoryRiskDetector 生成风险告警
4. RuleBasedPlanner 生成动作建议
5. GuardrailPolicy 检查动作是否安全
6. TickSummary 生成摘要
7. 写 trace
8. 返回 TickResult
```

### 第 36-37 行：开始写运行记录

```python
trace = TraceLogger(trace_path)
trace.write("tick_started", {"db_path": str(db_path)})
```

意思是：

```text
创建一个 trace（运行记录）写入器。
先记录一次 tick_started，表示巡检开始了。
```

变量含义：

```text
trace = 运行记录器
trace_path = 运行记录文件路径
"tick_started" = 事件名
{"db_path": str(db_path)} = 事件附带信息
```

为什么需要 trace？

```text
因为 Agent 不是只要最终答案。
我们还要能回看它做过什么、什么时候做的、用了哪个数据库。
```

### 第 39-41 行：读取库存上下文

```python
context = DataGateway(db_path).load_inventory_context()
```

意思是：

```text
DataGateway 去数据库里读数据。
然后把商品、库存、供应商、补货策略、运输规则整理成一个 InventoryContext。
```

变量含义：

```text
context = InventoryContext（库存上下文）
```

为什么要有 context？

```text
数据库里数据分散在多张表。
Detector、Planner、Explainer 如果都自己查数据库，代码会乱。
所以先由 DataGateway 统一读出来，后面组件只看 context。
```

### 第 43-47 行：检测风险，再生成建议

```python
alerts = InventoryRiskDetector().detect(context)
actions = RuleBasedPlanner().plan(alerts, context)
```

这两句是 Agent 决策链的核心。

第一句：

```text
InventoryRiskDetector 是库存风险检测器。
它输入 context，输出 alerts。
```

第二句：

```text
RuleBasedPlanner 是规则计划器。
它输入 alerts 和 context，输出 actions。
context 让它能计算补货量、选择供应商、判断供应商缺口。
```

变量含义：

```text
alerts = 告警列表，例如 ALERT-STOCK-SKU-A
actions = 动作建议列表，例如 ACT-RESTOCK-SKU-A
```

重点：

```text
这一步还没有写数据库。
alerts 和 actions 都只是内存里的对象。
```

### 第 49-70 行：通过安全护栏过滤动作

```python
guardrail = GuardrailPolicy()
guarded_actions = []
for action in actions:
    decision = guardrail.check(action)
    if decision.allowed:
        action.requires_approval = decision.requires_approval
        guarded_actions.append(action)
```

意思是：

```text
Planner 可以提出建议。
但是建议不能直接展示或执行，必须先过 GuardrailPolicy（安全护栏策略）。
```

变量含义：

```text
guardrail = 安全护栏对象
guarded_actions = 通过安全检查后的动作建议
action = 当前正在检查的一条动作建议
decision = 安全检查结果
decision.allowed = 是否允许这个动作进入下一步
decision.requires_approval = 是否必须人工审批
```

为什么要有 `guarded_actions`？

```text
actions 是 Planner 原始生成的建议。
guarded_actions 是安全护栏检查后还允许留下的建议。
```

当前版本里，补货动作的结果是：

```text
allowed = True
requires_approval = True
```

也就是说：

```text
可以建议补货，但必须等用户 approve。
```

### 第 72-88 行：生成摘要并返回结果

```python
summary = TickSummary(
    scanned_skus=len(context.products),
    alerts=len(alerts),
    high_risk_alerts=sum(1 for alert in alerts if alert.severity == "high"),
    actions=len(guarded_actions),
)
return TickResult(alerts=alerts, actions=guarded_actions, summary=summary)
```

意思是：

```text
把本次巡检的数字统计出来。
然后返回给 CLI。
```

字段含义：

```text
scanned_skus = 扫描了多少个商品
alerts = 发现多少条告警
high_risk_alerts = 高风险告警数量
actions = 通过安全护栏的动作建议数量
```

注意这里返回的是：

```text
alerts = 原始告警
actions = 通过安全检查后的 guarded_actions
summary = 本次巡检摘要
```

### 第 91-125 行：`approve_action` 真正执行动作

```python
def approve_action(db_path: Path, trace_path: Path, action_id: str) -> ToolResult:
```

意思是：

```text
给我一个用户批准的 action_id。
我会找到这个动作，并交给工具执行。
```

参数含义：

```text
db_path = 数据库路径
trace_path = 运行记录路径
action_id = 用户批准的动作编号，例如 ACT-RESTOCK-SKU-A
```

整体流程：

```text
1. 重新 run_tick
2. 从最新动作建议里找到 action_id
3. 找不到就返回失败
4. 找到就交给 ToolRegistry 执行
5. 写 action_approved 运行记录
6. 返回 ToolResult
```

关键代码：

```python
tick_result = run_tick(db_path=db_path, trace_path=trace_path)
action = next((item for item in tick_result.actions if item.action_id == action_id), None)
```

为什么 approve 时要重新跑 `run_tick`？

```text
因为库存数据可能已经变了。
用户批准时，系统应该基于当前最新数据重新确认这个建议还存在。
```

如果找不到 action：

```python
if action is None:
    return ToolResult(success=False, message=f"未找到 action {action_id}")
```

意思是：

```text
这个动作编号当前不存在，或者库存状态变了，现在已经不建议执行它。
```

真正执行在这里：

```python
result = ToolRegistry(db_path).execute(action)
```

意思是：

```text
把已经批准的 action 交给 ToolRegistry（工具注册表）执行。
```

### 第 128-152 行：`explain_sku` 解释一个 SKU

```python
def explain_sku(db_path: Path, trace_path: Path, sku: str) -> InventoryExplanation:
```

意思是：

```text
给我数据库路径、运行记录路径、商品编码 sku。
我返回这个商品的库存解释对象 InventoryExplanation。
```

核心代码：

```python
context = DataGateway(db_path).load_inventory_context()
pending_task = _load_pending_restock_tasks_by_sku(db_path).get(sku)
explanation = InventoryExplainer().explain(
    context,
    sku,
    pending_task_id=pending_task.task_id if pending_task else None,
    pending_task_status=pending_task.status if pending_task else None,
)
```

意思是：

```text
先读库存上下文。
再查这个 SKU 是否已经有 pending 补货任务。
再交给 InventoryExplainer 生成解释。
```

这一步会不会写数据库？

```text
不会写业务任务。
只写 sku_explained 运行记录。
```

### `list_tasks`：查看本地任务

这段代码可以理解成：

```text
从 OpsTask 表里把任务读出来，整理成 CLI 好打印的任务视图。
```

入口是：

```python
list_tasks(db_path, status=None)
```

变量含义：

```text
db_path = 数据库路径
status = 可选任务状态，例如 pending、completed、cancelled
OpsTask = 数据库里的运营任务
OpsTaskView = 给 CLI 展示用的任务视图
```

它会把 `payload_json` 里的字段解析出来：

```text
suggested_quantity = 建议补货量
supplier_code = 建议供应商
```

所以 `tasks` 命令能看到：

```text
TASK-ACT-RESTOCK-SKU-A
SKU-A
pending
200
SUP-1
```

### `complete_task`：标记任务完成

这段代码可以理解成：

```text
它不采购、不改真实库存。
它只是把本地任务从 pending 改成 completed，并记录你实际处理了多少。
```

入口是：

```python
complete_task(db_path, trace_path, task_id, actual_quantity, note)
```

变量含义：

```text
task_id = 任务编号，例如 TASK-ACT-RESTOCK-SKU-A
actual_quantity = 实际处理数量，例如 200
note = 人工备注，例如“已向 SUP-1 下单”
```

整体流程：

```text
1. 按 task_id 找 OpsTask
2. 读取 payload_json
3. 写入 actual_quantity 和 completion_note
4. 把 status 改成 completed
5. 写 AgentDecision，decision_type = task_completed
6. 写 trace，event_type = task_completed
7. 返回结果
```

### `cancel_task`：取消任务

这段代码可以理解成：

```text
它把本地任务从 pending 改成 cancelled，并记录取消原因。
```

入口是：

```python
cancel_task(db_path, trace_path, task_id, reason)
```

变量含义：

```text
reason = 取消原因，例如“供应商库存需要人工复核”
```

整体流程：

```text
1. 按 task_id 找 OpsTask
2. 读取 payload_json
3. 写入 cancel_reason
4. 把 status 改成 cancelled
5. 写 AgentDecision，decision_type = task_cancelled
6. 写 trace，event_type = task_cancelled
7. 返回结果
```

### `_load_pending_restock_tasks_by_sku`：避免重复建议

这段代码可以理解成：

```text
它把当前所有 pending 补货任务按 SKU 整理成字典。
```

然后 `run_tick` 会用它判断：

```text
如果 SKU-A 已经有 pending 补货任务，
就不再重复生成 ACT-RESTOCK-SKU-A。
```

注意：

```text
风险告警仍然存在。
只是动作建议被抑制，因为这个问题已经进入任务处理队列。
```

一句话总结 `app.py`：

```text
app.py = Agent 的调度中心。
tick、approve、explain、tasks、complete、cancel 的真正流程都在这里串起来。
```

---

## 4. `schemas.py`：Agent 内部传递的数据对象

文件路径：

```text
ecommerce_ops_agent/agent/schemas.py
```

这个文件可以理解成“数据说明书”。

它不做业务计算，也不查数据库。它只定义 Agent 内部传来传去的对象长什么样。

Pydantic 是 Python 的数据校验库。这里的 `BaseModel` 可以理解成“有固定字段的数据对象”。

### 第 4-12 行：`EvidenceRef` 是证据引用

```python
class EvidenceRef(BaseModel):
    source_ref: str
    summary: str
```

意思是：

```text
EvidenceRef 记录一条判断证据。
```

里面有：

```text
source_ref = 证据来源编号
summary = 给人看的证据摘要
```

例如：

```text
source_ref = inventory:SKU-A
summary = 当前可用库存 20，日均销量 10
```

为什么要有 EvidenceRef？

```text
因为 Agent 不能只说“我觉得有风险”。
它必须能说明这个判断来自哪里。
```

### 第 15-31 行：`Alert` 是告警

```python
class Alert(BaseModel):
    alert_id: str
    alert_type: str
    severity: str
    target_ref: str
    title: str
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)
```

意思是：

```text
Alert 是 Detector（检测器）发现的问题。
```

字段含义：

```text
alert_id = 告警编号，例如 ALERT-STOCK-SKU-A
alert_type = 告警类型，例如 inventory_stockout_risk（库存断货风险）
severity = 风险等级，例如 high（高风险）或 medium（中风险）
target_ref = 告警对象，例如 SKU-A
title = 告警标题
reason = 为什么有风险
evidence = 支撑这个判断的证据列表
```

Alert 在流程里的位置：

```text
DataGateway 读出 context
  -> InventoryRiskDetector 检测
  -> 生成 Alert
```

注意：

```text
Alert 只是告警。
它不是补货任务。
它也不会自动执行任何动作。
```

### 第 34-48 行：`ActionProposal` 是动作建议

```python
class ActionProposal(BaseModel):
    action_id: str
    action_type: str
    risk_level: str
    target_ref: str
    params: dict = Field(default_factory=dict)
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)
    requires_approval: bool = True
```

意思是：

```text
ActionProposal 是 Planner（计划器）根据告警生成的“建议做什么”。
```

字段含义：

```text
action_id = 动作编号，例如 ACT-RESTOCK-SKU-A
action_type = 动作类型，例如 create_restock_task（创建补货任务）
risk_level = 风险等级，来自 Alert
target_ref = 动作目标，例如 SKU-A
params = 执行动作需要的参数
reason = 为什么建议这个动作
evidence = 这个建议引用的证据
requires_approval = 是否需要人工审批
```

`params` 的例子：

```python
{
    "sku": "SKU-A",
    "suggested_quantity": 200,
    "target_stock": 230,
    "supplier_code": "SUP-1",
    "supplier_limited": True,
    "unfilled_quantity": 10,
}
```

意思是：

```text
这条建议不只说“给 SKU-A 补货”。
它还记录建议补多少、目标库存是多少、选哪个供应商、供应商是否不够货。
```

重点：

```text
ActionProposal 还是建议。
只有用户 approve 后，才可能变成真正的 OpsTask。
```

### 第 51-57 行：`TickSummary` 是巡检摘要

```python
class TickSummary(BaseModel):
    scanned_skus: int
    alerts: int
    high_risk_alerts: int
    actions: int
```

意思是：

```text
TickSummary 是一次 tick 的统计结果。
```

里面有：

```text
scanned_skus = 扫描了多少个 SKU
alerts = 发现多少条告警
high_risk_alerts = 高风险告警数量
actions = 动作建议数量
```

它主要给谁用？

```text
CLI 顶部摘要
trace 运行记录
测试断言
```

### `OpsTaskView` 是任务视图

```python
class OpsTaskView(BaseModel):
    task_id: str
    task_type: str
    sku: str
    status: str
    suggested_quantity: int | None = None
    supplier_code: str | None = None
    payload: dict = Field(default_factory=dict)
```

意思是：

```text
OpsTaskView 不是数据库表。
它是把数据库里的 OpsTask 加上 payload_json 里的关键字段，整理成更好展示的对象。
```

字段含义：

```text
task_id = 任务编号
task_type = 任务类型，例如 restock
sku = 商品编码
status = 任务状态，pending/completed/cancelled
suggested_quantity = 建议补货量
supplier_code = 建议供应商
payload = 原始任务参数
```

### 第 60-80 行：`InventoryExplanation` 是解释结果

```python
class InventoryExplanation(BaseModel):
    sku: str
    severity: str | None = None
    on_hand: int
    in_transit: int
    available_stock: int
    daily_sales: float
    days_until_stockout: float | None = None
    lead_time_days: int
    risk_gap_days: float | None = None
    recommended_action_id: str | None = None
    suggested_quantity: int | None = None
    supplier_code: str | None = None
    pending_task_id: str | None = None
    pending_task_status: str | None = None
    requires_approval: bool = False
    evidence: list[EvidenceRef] = Field(default_factory=list)
    explanation: str
```

意思是：

```text
InventoryExplanation 是 explain 命令返回的结构化解释对象。
```

它不是只返回一段文字，而是把关键数据都拆成字段：

```text
sku = 商品编码
severity = 风险等级
on_hand = 平台仓现货库存
in_transit = 在途库存
available_stock = 可用库存，也就是现货 + 在途
daily_sales = 日均销量
days_until_stockout = 预计几天后断货
lead_time_days = 补货预计需要几天
risk_gap_days = 供应缺口
recommended_action_id = 建议动作编号
suggested_quantity = 建议补货量
supplier_code = 建议供应商
pending_task_id = 已有待处理任务编号
pending_task_status = 已有任务状态
requires_approval = 是否需要审批
evidence = 证据列表
explanation = 最终给人看的解释文字
```

为什么不只返回一段文字？

```text
因为结构化字段可以被 CLI 打印。
测试可以检查字段是否正确。
未来前端可以分块展示。
未来 LLM（Large Language Model，大语言模型）也可以基于字段润色，而不是胡编。
```

一句话总结 `schemas.py`：

```text
schemas.py = Agent 内部数据对象定义。
你先看懂 Alert、ActionProposal、InventoryExplanation，后面的代码就容易多了。
```

---

## 5. `data_gateway.py`：把数据库整理成上下文

文件路径：

```text
ecommerce_ops_agent/gateway/data_gateway.py
```

DataGateway 可以理解成“数据网关”。

它的职责不是判断风险，而是把数据库里的多张表读出来，整理成一个统一对象。

一句话理解：

```text
DataGateway = 从数据库取数据，并打包成 InventoryContext。
```

### 第 17-30 行：`InventoryContext` 是库存上下文

```python
@dataclass(frozen=True)
class InventoryContext:
    products: list[Product]
    inventory_snapshots: list[InventorySnapshot]
    reorder_policy: ReorderPolicy
    suppliers: list[Supplier]
    supplier_products: list[SupplierProduct]
    transit_rules: list[TransitRule]
```

意思是：

```text
InventoryContext 是一次库存判断需要的全部只读数据。
```

里面有：

```text
products = 商品列表
inventory_snapshots = 库存快照列表
reorder_policy = 补货策略
suppliers = 供应商列表
supplier_products = 供应商和商品的关系
transit_rules = 运输规则
```

为什么要把它们放在一个 context 里？

```text
因为判断库存风险不能只看库存数量。
还要看日均销量、供应商交期、运输时间、补货策略。
```

context 是 Context（上下文），在这里就是“做判断所需的完整背景数据”。

### 第 33-35 行：保存数据库路径

```python
class DataGateway:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
```

意思是：

```text
创建 DataGateway 时，先告诉它数据库文件在哪里。
```

变量含义：

```text
db_path = SQLite 数据库文件路径
self.db_path = 把路径保存在这个对象里，后面查询时使用
```

### 第 37-48 行：一次性读取 Agent 需要的表

```python
def load_inventory_context(self) -> InventoryContext:
    with get_session(self.db_path) as session:
        products = session.exec(select(Product)).all()
        snapshots = session.exec(select(InventorySnapshot)).all()
        policy = session.exec(select(ReorderPolicy)).first()
        suppliers = session.exec(select(Supplier)).all()
        supplier_products = session.exec(select(SupplierProduct)).all()
        transit_rules = session.exec(select(TransitRule)).all()
```

意思是：

```text
打开数据库会话 session。
把后续判断需要的表一次性读出来。
```

变量含义：

```text
session = 数据库会话，用来查询 SQLite
products = 所有商品
snapshots = 所有库存快照
policy = 第一条补货策略
suppliers = 所有供应商
supplier_products = 供应商和 SKU 的关系
transit_rules = 仓库运输规则
```

为什么不是每个组件自己查数据库？

```text
因为那样 Detector、Planner、Explainer 都会和数据库细节绑死。
现在它们只依赖 InventoryContext，代码更容易测试，也更容易替换数据来源。
```

### 第 49-59 行：没有策略时给默认策略，并返回上下文

```python
if policy is None:
    policy = ReorderPolicy()

return InventoryContext(
    products=products,
    inventory_snapshots=snapshots,
    reorder_policy=policy,
    suppliers=suppliers,
    supplier_products=supplier_products,
    transit_rules=transit_rules,
)
```

意思是：

```text
如果数据库里没有补货策略，就创建一个默认 ReorderPolicy。
然后把所有数据装进 InventoryContext 返回。
```

返回后谁会用它？

```text
InventoryRiskDetector 用它判断风险
RuleBasedPlanner 间接通过 Alert 使用它的结果
InventoryExplainer 用它解释风险
```

一句话总结 `data_gateway.py`：

```text
data_gateway.py = 数据读取层。
它不判断、不建议、不执行，只负责把数据库数据整理成 context。
```

---

## 6. `inventory_risk.py`：风险告警怎么产生

文件路径：

```text
ecommerce_ops_agent/detectors/inventory_risk.py
```

Detector 是检测器。这个文件负责回答一个问题：

```text
哪些 SKU 有断货风险？
```

它不负责：

```text
不负责决定补多少
不负责创建任务
不负责写数据库
```

### 第 5-12 行：估算完整补货周期

```python
def estimate_lead_time(context: InventoryContext) -> int:
    transit_days = max((rule.standard_days for rule in context.transit_rules), default=0)
    supplier_days = max((supplier.default_lead_time_days for supplier in context.suppliers), default=0)
    return supplier_days + transit_days + context.reorder_policy.prep_days
```

意思是：

```text
根据上下文估算补货一共需要几天。
```

变量含义：

```text
transit_days = 运输需要几天
supplier_days = 供应商交货需要几天
prep_days = 内部备货处理需要几天
```

公式是：

```text
补货周期 = 供应商交期 + 运输时间 + 内部备货时间
```

demo 例子：

```text
supplier_days = 7
transit_days = 7
prep_days = 2
lead_time_days = 16
```

为什么用 `max`？

```text
当前简单版本按最保守的最长时间估算。
如果有多条运输规则或多个供应商，就取最大的天数。
```

### 第 15-23 行：`InventoryRiskDetector.detect` 的入口

```python
class InventoryRiskDetector:
    def detect(self, context: InventoryContext) -> list[Alert]:
        snapshots_by_sku = {item.sku: item for item in context.inventory_snapshots}
        alerts: list[Alert] = []
```

意思是：

```text
给检测器一份库存上下文 context。
它返回 Alert（告警）列表。
```

变量含义：

```text
snapshots_by_sku = 按 SKU 建好的库存字典
alerts = 最终要返回的告警列表
```

为什么要建 `snapshots_by_sku`？

```text
因为后面会逐个商品检查。
用字典可以快速通过 product.sku 找到对应库存。
```

例如：

```text
snapshots_by_sku["SKU-A"] = SKU-A 的库存快照
```

### 第 25-30 行：逐个商品检查

```python
for product in context.products:
    snapshot = snapshots_by_sku.get(product.sku)
    if snapshot is None or product.daily_sales <= 0:
        continue
```

意思是：

```text
遍历所有商品。
找到这个商品对应的库存快照。
如果没有库存快照，或者日均销量小于等于 0，就跳过。
```

变量含义：

```text
product = 当前正在检查的商品
snapshot = 当前商品的库存快照
product.daily_sales = 日均销量
continue = 跳过当前商品，检查下一个商品
```

为什么日均销量小于等于 0 要跳过？

```text
因为后面要用 available / daily_sales 计算还能卖几天。
daily_sales 为 0 会导致除法无意义。
```

### 第 32-38 行：计算断货风险核心数字

```python
available = snapshot.on_hand + snapshot.in_transit
days_until_stockout = available / product.daily_sales
lead_time_days = estimate_lead_time(context)
risk_gap = lead_time_days - days_until_stockout
```

意思是：

```text
先算库存还能卖几天。
再算补货要几天。
最后算中间差了几天。
```

变量含义：

```text
available = 可用库存 = 平台仓现货 + 在途库存
days_until_stockout = 预计几天后断货
lead_time_days = 补货预计需要几天
risk_gap = 供应缺口 = 补货周期 - 可售天数
```

SKU-A 例子：

```text
on_hand = 20
in_transit = 0
available = 20
daily_sales = 10
days_until_stockout = 20 / 10 = 2 天
lead_time_days = 16 天
risk_gap = 16 - 2 = 14 天
```

这说明：

```text
SKU-A 预计 2 天后断货。
但补货需要 16 天。
中间有 14 天供应缺口。
```

### 第 40-45 行：判断是否生成告警

```python
if days_until_stockout <= context.reorder_policy.high_risk_days or risk_gap > 0:
    severity = "high" if product.is_priority or risk_gap >= 3 else "medium"
```

意思是：

```text
只要满足任意一个条件，就生成库存风险告警：
1. 库存可售天数已经低于高风险阈值；
2. 补货时间比库存可售时间更长。
```

变量含义：

```text
context.reorder_policy.high_risk_days = 高风险天数阈值
risk_gap > 0 = 补货赶不上销售
severity = 风险等级
product.is_priority = 是否重点商品
```

风险等级怎么定？

```text
如果是重点商品，或者供应缺口大于等于 3 天，就定为 high（高风险）。
否则定为 medium（中风险）。
```

### 第 45-67 行：创建 Alert 告警对象

```python
alerts.append(
    Alert(
        alert_id=f"ALERT-STOCK-{product.sku}",
        alert_type="inventory_stockout_risk",
        severity=severity,
        target_ref=product.sku,
        title=f"{product.sku} 存在断货风险",
        reason=(
            f"预计 {days_until_stockout:.1f} 天后断货，"
            f"补货预计需要 {lead_time_days} 天。"
        ),
        evidence=[
            EvidenceRef(
                source_ref=f"inventory:{product.sku}",
                summary=f"当前可用库存 {available}，日均销量 {product.daily_sales}",
            ),
            EvidenceRef(
                source_ref=f"policy:reorder:{context.reorder_policy.organization_id}",
                summary=f"高风险阈值 {context.reorder_policy.high_risk_days} 天",
            ),
        ],
    )
)
```

意思是：

```text
把刚才算出来的风险，包装成一条 Alert 告警。
```

Alert 里面有：

```text
alert_id = 告警编号
alert_type = 告警类型
severity = 风险等级
target_ref = 哪个 SKU
title = 告警标题
reason = 风险原因
evidence = 支撑这个判断的证据
```

为什么要放 evidence？

```text
因为后面的 Planner 和 Explainer 都会复用这些证据。
这样 action 和 explain 都能追溯到同一份判断依据。
```

### 第 69 行：返回所有告警

```python
return alerts
```

意思是：

```text
检测完成，把所有库存风险告警返回给 app.py。
```

一句话总结 `inventory_risk.py`：

```text
inventory_risk.py = 风险检测器。
它只判断“有没有断货风险”，并生成 Alert。
它不决定补多少，也不执行补货。
```

---

## 7. `planner.py`：告警怎么变成动作建议

文件路径：

```text
ecommerce_ops_agent/agent/planner.py
```

Planner 是计划器。这个文件负责回答：

```text
发现这个告警后，建议做什么？
```

它不负责判断风险是否存在，因为风险已经由 Detector 生成 Alert 了。

它也不负责执行动作，因为执行必须等 approve。

### `RuleBasedPlanner.plan` 的入口

```python
class RuleBasedPlanner:
    def plan(
        self,
        alerts: list[Alert],
        context: InventoryContext | None = None,
    ) -> list[ActionProposal]:
        actions: list[ActionProposal] = []
```

意思是：

```text
给计划器一组 alerts。
如果有 context（库存上下文），就按真实业务字段计算补货建议。
如果没有 context，就保留旧版固定数量逻辑。
最后返回一组 actions。
```

变量含义：

```text
alerts = 告警列表
context = 库存上下文，里面有商品、库存、供应商、补货策略、运输规则
actions = 动作建议列表
```

这里的 Rule Based 是“基于规则”。意思是：

```text
当前版本不是大模型自由规划。
它是按确定性业务规则从告警生成建议。
```

### 只处理库存断货告警

```python
for alert in alerts:
    if alert.alert_type != "inventory_stockout_risk":
        continue
```

意思是：

```text
逐条看告警。
如果这条告警不是库存断货风险，就跳过。
```

变量含义：

```text
alert = 当前正在处理的一条告警
alert.alert_type = 告警类型
continue = 不处理这条，继续下一条
```

为什么这样写？

```text
因为未来可能会有其他告警类型，例如退款异常、广告费用异常、物流异常。
当前版本的 Planner 只会处理库存断货风险。
```

### 有 context 时：进入新版补货计算

```python
if context is None:
    actions.append(self._legacy_restock_action(alert))
    continue

actions.append(self._context_aware_restock_action(alert, context))
```

意思是：

```text
如果没有 context，就用旧版逻辑。
如果有 context，就进入新版补货计算。
```

为什么要保留旧版逻辑？

```text
因为有些旧测试或旧调用只传 alerts。
保留旧逻辑可以避免旧入口直接报错。
但 run_tick 和 explain 现在都会传 context，所以主流程走新版逻辑。
```

### 新版整体流程

```text
1. 找到这个 SKU 的商品资料
2. 找到这个 SKU 的库存快照
3. 计算当前可用库存
4. 计算补货周期
5. 计算目标库存
6. 计算原始补货缺口
7. 找供应商和 MOQ（最小起订量）
8. 把补货缺口按 MOQ 向上取整
9. 如果供应商库存不够，就按供应商库存封顶
10. 标记还差多少
11. 返回 ActionProposal（动作建议）
```

### 找商品和库存

```python
product = next((item for item in context.products if item.sku == alert.target_ref), None)
snapshot = next(
    (item for item in context.inventory_snapshots if item.sku == alert.target_ref),
    None,
)
```

意思是：

```text
alert.target_ref 是告警对应的 SKU。
Planner 用这个 SKU 去 context 里找商品资料和库存资料。
```

变量含义：

```text
product = 商品资料，里面有 SKU、名称、日均销量、是否重点商品
snapshot = 库存快照，里面有平台仓库存和在途库存
alert.target_ref = 当前告警指向的 SKU，例如 SKU-A
```

### 计算目标库存和原始补货缺口

```python
available_stock = snapshot.on_hand + snapshot.in_transit
lead_time_days = estimate_lead_time(context)
safety_stock_days = context.reorder_policy.safety_stock_days
target_coverage_days = lead_time_days + safety_stock_days
target_stock = ceil(product.daily_sales * target_coverage_days)
raw_restock_quantity = max(target_stock - available_stock, 0)
```

意思是：

```text
available_stock = 当前可用库存
lead_time_days = 补货总周期
safety_stock_days = 安全库存天数
target_coverage_days = 想覆盖的总天数
target_stock = 目标库存
raw_restock_quantity = 原始补货缺口
```

SKU-A 的例子：

```text
当前可用库存 available_stock = 20
日均销量 daily_sales = 10
补货周期 lead_time_days = 16
安全库存 safety_stock_days = 7

目标覆盖天数 target_coverage_days = 16 + 7 = 23 天
目标库存 target_stock = 10 * 23 = 230 件
原始补货缺口 raw_restock_quantity = 230 - 20 = 210 件
```

也就是说：

```text
SKU-A 不是固定建议补 120 件。
它现在会先算：为了撑过补货周期并保留安全库存，一共需要多少库存。
```

### 供应商、MOQ 和库存限制

```python
min_order_quantity = max(supplier_product.min_order_quantity, 1)
rounded_restock_quantity = self._round_up_to_moq(
    raw_restock_quantity,
    min_order_quantity,
)
supplier_stock = max(supplier_product.supplier_stock, 0)
suggested_quantity = min(rounded_restock_quantity, supplier_stock)
unfilled_quantity = max(raw_restock_quantity - suggested_quantity, 0)
supplier_limited = suggested_quantity < raw_restock_quantity
```

意思是：

```text
先按 MOQ（Minimum Order Quantity，最小起订量）向上取整。
再看供应商库存够不够。
如果供应商库存不够，就不能建议超过供应商库存的数量。
同时记录还差多少。
```

SKU-A 的例子：

```text
原始补货缺口 raw_restock_quantity = 210
MOQ min_order_quantity = 50
MOQ 取整后 rounded_restock_quantity = 250
供应商库存 supplier_stock = 200

建议补货 suggested_quantity = min(250, 200) = 200
剩余缺口 unfilled_quantity = 210 - 200 = 10
supplier_limited = True
```

所以新版 planner 会说：

```text
建议向 SUP-1 补货 200 件。
但供应商库存不足，仍有 10 件缺口，需要人工审批时确认。
```

### 选择供应商

如果一个 SKU 有多个供应商，Planner 会排序选择一个：

```text
1. 优先选不缺货的供应商
2. 如果都缺货，选能供最多货的供应商
3. 再看可靠性 reliability_score
4. 最后看交期，交期越短越好
```

这里的 reliability_score 是“供应商可靠性评分”。

当前 demo 数据只有一个供应商：

```text
SUP-1 = Demo Supplier One
```

所以 SKU-A 会选择 SUP-1。

### 返回 ActionProposal 动作建议

新版 `params` 不再只有 SKU 和固定数量，而是包含完整计算证据：

```python
{
    "sku": "SKU-A",
    "suggested_quantity": 200,
    "target_stock": 230,
    "available_stock": 20,
    "raw_restock_quantity": 210,
    "rounded_restock_quantity": 250,
    "lead_time_days": 16,
    "safety_stock_days": 7,
    "supplier_code": "SUP-1",
    "supplier_name": "Demo Supplier One",
    "supplier_stock": 200,
    "min_order_quantity": 50,
    "supplier_limited": True,
    "unfilled_quantity": 10,
}
```

字段含义：

```text
suggested_quantity = 最终建议补货数量
target_stock = 目标库存
available_stock = 当前可用库存
raw_restock_quantity = 没考虑 MOQ 和供应商库存前的原始缺口
rounded_restock_quantity = 按 MOQ 向上取整后的数量
supplier_code = 供应商编码
supplier_name = 供应商名称
supplier_stock = 供应商当前可供数量
min_order_quantity = MOQ，最小起订量
supplier_limited = 供应商库存是否限制了建议数量
unfilled_quantity = 供应商供完后仍未满足的数量
```

为什么这些字段都要放进 `params`？

```text
因为 approve 后 create_restock_task 会把 params 写进 OpsTask.payload_json。
以后回看这个补货任务，就能知道当时为什么建议补 200 件、为什么选 SUP-1。
```

一句话总结 `planner.py`：

```text
planner.py = 把 Alert 翻译成带业务计算证据的 ActionProposal。
它会计算建议补货量、选择供应商、标记供应商缺口。
它仍然只提出建议，不执行动作。
```

---

## 8. `intent_router.py`：ask 问题怎么分流

文件路径：

```text
ecommerce_ops_agent/agent/intent_router.py
```

IntentRouter 是意图路由器。它可以理解成：

```text
它不负责回答问题。
它只判断用户这句话应该交给哪个已有能力处理。
```

入口是这一句：

```python
IntentRouter().route(question)
```

意思是：

```text
给我一句用户问题 question。
我返回一个 RoutedIntent，里面有 intent 和 sku。
```

整体流程：

```text
1. 从问题里找 SKU，比如 SKU-A
2. 如果问题里有“为什么、原因、解释”，路由到 explain_sku
3. 如果问题里有“报告、摘要、总结”，路由到 report
4. 如果问题里有“批准、审批、动作、建议”，路由到 action_proposals
5. 如果问题里有“风险、告警、库存”，路由到 inventory_risks
6. 都不匹配，就返回 unknown
```

关键代码可以理解成：

```python
if sku and any(word in question for word in ["为什么", "原因", "解释"]):
    return RoutedIntent(intent="explain_sku", sku=sku)
```

意思是：

```text
如果问题里有 SKU，并且用户是在问为什么，
就把这个问题交给 explain_sku。
```

例如：

```text
SKU-A 为什么有风险？
  -> intent = explain_sku
  -> sku = SKU-A
```

再比如：

```text
现在有什么库存风险？
  -> intent = inventory_risks
  -> sku = None
```

这里为什么不用 LLM？

```text
当前问题类型还很少。
用规则更透明，测试也更稳定。
以后问题类型多了，再考虑用 LLM 或分类器替换这一层。
```

一句话总结 `intent_router.py`：

```text
intent_router.py = ask 命令的分流器。
它把自然语言问题转成 Agent 已有能力可以执行的固定意图。
```

---

## 9. `llm/client.py` 和 `llm/prompts.py`：LLM 怎么被限制在文本层

文件路径：

```text
ecommerce_ops_agent/llm/client.py
ecommerce_ops_agent/llm/prompts.py
```

这两个文件可以理解成：

```text
client.py 负责“怎么调用 LLM”。
prompts.py 负责“允许 LLM 说什么、不能说什么”。
```

它们不负责判断库存风险，也不负责执行工具。

### `LLMConfig`

```python
LLMConfig(enabled=True, api_key=..., model=...)
```

意思是：

```text
保存一次 LLM 调用需要的配置。
环境变量和 YAML 文件由 config.py 统一读取，cli.py 再把结果转换成 LLMConfig。
```

需要的参数：

```text
OPENAI_API_KEY = OpenAI API key
OPENAI_MODEL = 要使用的模型
OPENAI_BASE_URL = 可选，默认是 https://api.openai.com/v1
OPENAI_TIMEOUT_SECONDS = 可选，默认 30 秒
```

为什么代码里不写死默认模型？

```text
模型会更新。
把模型放到 OPENAI_MODEL 里，可以让你自己选择，不需要每次改源码。
```

### `OpenAIResponsesClient`

```python
OpenAIResponsesClient(config).generate_text(purpose=..., prompt=...)
```

意思是：

```text
用 OpenAI Responses API 生成一段文本。
```

这里的 `purpose` 是用途，例如：

```text
sku_explanation = SKU 风险解释润色
ops_report = 运营报告润色
```

### `prompts.py`

prompt（提示词）里最重要的限制是：

```text
不要新增证据。
不要改变 SKU、库存、销量、断货天数、补货周期、供应缺口和审批要求。
不要说已经执行补货。
```

也就是说：

```text
LLM 只能把已有结构化证据说得更自然。
LLM 不能决定哪个 SKU 有风险。
LLM 不能决定要不要补货。
LLM 不能绕过 approve。
```

一句话总结 `llm/`：

```text
llm/ = 可选文本增强层。
它让 explain、ask、report 更像人话，但不改变 Agent 的业务决策。
```

---

## 10. `policy.py`：为什么动作必须审批

文件路径：

```text
ecommerce_ops_agent/guardrails/policy.py
```

Guardrail 是安全护栏。这个文件负责回答：

```text
这个动作能不能进入下一步？
这个动作需不需要人工审批？
```

它存在的原因很简单：

```text
Planner 可以生成建议，但 Agent 不能随便执行任何建议。
尤其未来接入大模型后，更需要白名单和审批。
```

### 第 6-9 行：`GuardrailDecision` 是安全检查结果

```python
class GuardrailDecision(BaseModel):
    allowed: bool
    requires_approval: bool
    reason: str
```

意思是：

```text
每次安全检查都会返回一个 GuardrailDecision。
```

字段含义：

```text
allowed = 是否允许这个动作
requires_approval = 是否需要人工审批
reason = 为什么允许或拦截
```

### 第 12-20 行：配置允许动作和必须审批动作

```python
class GuardrailPolicy:
    allowed_actions = {"create_restock_task"}
    always_approval_actions = {"create_restock_task"}
```

意思是：

```text
当前只允许 create_restock_task 这一种动作。
而且这种动作永远需要人工审批。
```

变量含义：

```text
allowed_actions = 工具白名单
always_approval_actions = 必须审批的动作类型
```

为什么补货也必须审批？

```text
因为补货会影响真实运营。
即使系统判断有风险，也应该由人确认后再创建任务。
```

### 第 22-31 行：拦截不在白名单的动作

```python
def check(self, action: ActionProposal) -> GuardrailDecision:
    if action.action_type not in self.allowed_actions:
        return GuardrailDecision(
            allowed=False,
            requires_approval=True,
            reason=f"动作 {action.action_type} 不在工具白名单中。",
        )
```

意思是：

```text
检查 action.action_type 是否在 allowed_actions 里。
如果不在，就直接拦截。
```

变量含义：

```text
action = Planner 生成的动作建议
action.action_type = 动作类型
self.allowed_actions = 当前允许的动作集合
```

例如未来如果出现：

```text
action_type = issue_refund（退款）
```

当前版本会拦截：

```text
allowed = False
```

### 第 33-41 行：判断是否需要审批

```python
requires_approval = (
    action.action_type in self.always_approval_actions
    or action.risk_level in {"medium", "high"}
    or action.requires_approval
)
```

意思是：

```text
只要满足任意一个条件，就需要人工审批。
```

三个条件是：

```text
1. 这个动作类型本来就配置为必须审批
2. 风险等级是 medium（中风险）或 high（高风险）
3. action 自己声明 requires_approval=True
```

当前补货动作会满足：

```text
create_restock_task 在 always_approval_actions 里
action.requires_approval 本身也是 True
```

所以结果是：

```text
requires_approval = True
```

### 第 43-47 行：返回允许结果

```python
return GuardrailDecision(
    allowed=True,
    requires_approval=requires_approval,
    reason="动作在白名单中，执行前需要人工确认。" if requires_approval else "动作允许自动执行。",
)
```

意思是：

```text
如果动作在白名单里，就允许进入下一步。
但是否能自动执行，要看 requires_approval。
```

当前版本的补货动作会得到：

```text
allowed = True
requires_approval = True
reason = 动作在白名单中，执行前需要人工确认。
```

一句话总结 `policy.py`：

```text
policy.py = 安全护栏。
它保证 Agent 只能展示或执行白名单动作，并且补货必须人工 approve。
```

---

## 11. `explainer.py`：解释器怎么把结果翻译成人话

文件路径：

```text
ecommerce_ops_agent/agent/explainer.py
```

解释器这段代码可以理解成：

```text
它不负责判断风险。
它只是把已有风险判断翻译成人话。
```

入口是这一句：

```python
InventoryExplainer().explain(context, sku)
```

意思是：

```text
给我一份库存上下文 context。
再给我一个商品编码 sku。
我返回这个商品的解释对象 InventoryExplanation。
```

整体流程：

```text
1. 找到这个 SKU 的商品资料
2. 找到这个 SKU 的库存资料
3. 计算库存还能卖几天
4. 计算补货需要几天
5. 计算供应缺口
6. 复用 Detector 找风险等级
7. 复用 Planner 找建议动作、建议补货量和供应商
8. 复用 Guardrail 判断是否需要审批
9. 拼成人话
10. 返回结构化解释对象
```

### 第 15-17 行：找商品

```python
product = next((item for item in context.products if item.sku == sku), None)
if product is None:
    raise ValueError(f"未找到 SKU {sku}")
```

意思是：

```text
从所有商品里找目标 SKU。
找不到就报错。
```

这里的 product 里面有：

```text
sku = 商品编码
name = 商品名称
daily_sales = 日均销量
is_priority = 是否重点商品
```

为什么找不到要报错？

```text
因为没有商品资料，就无法解释销量、库存和风险。
```

### 第 21-24 行：找库存

```python
snapshot = next((item for item in context.inventory_snapshots if item.sku == sku), None)
on_hand = snapshot.on_hand if snapshot is not None else 0
in_transit = snapshot.in_transit if snapshot is not None else 0
available = on_hand + in_transit
```

意思是：

```text
找到这个 SKU 的库存快照。
然后算出当前可用库存。
```

变量含义：

```text
snapshot = 库存快照
on_hand = 当前平台仓现货
in_transit = 在途库存
available = 可用库存 = 现货 + 在途
```

例如 SKU-A：

```text
on_hand = 20
in_transit = 0
available = 20
```

如果找不到库存快照：

```text
on_hand = 0
in_transit = 0
available = 0
```

### 第 30-35 行：算风险核心数字

```python
lead_time_days = estimate_lead_time(context)
days_until_stockout = None
risk_gap_days = None
if product.daily_sales > 0:
    days_until_stockout = round(available / product.daily_sales, 1)
    risk_gap_days = round(lead_time_days - days_until_stockout, 1)
```

意思是：

```text
先算补货总共要几天。
再算现在库存还能卖几天。
最后算供应缺口。
```

变量含义：

```text
lead_time_days = 补货总共需要几天
days_until_stockout = 预计几天后断货
risk_gap_days = 供应缺口 = 补货时间 - 可售天数
```

SKU-A 的例子：

```text
available = 20
daily_sales = 10
days_until_stockout = 20 / 10 = 2 天

lead_time_days = 16 天

risk_gap_days = 16 - 2 = 14 天
```

所以解释器能说：

```text
预计 2 天后断货，但补货需要 16 天，因此有 14 天供应缺口。
```

为什么先设成 None？

```text
如果 daily_sales 为 0，就无法计算断货时间。
None 表示“没有可计算结果”。
```

### 第 39-42 行：复用已有判断

```python
alerts = InventoryRiskDetector().detect(context)
alert = next((item for item in alerts if item.target_ref == sku), None)
actions = RuleBasedPlanner().plan([alert] if alert else [], context)
action = actions[0] if actions else None
```

这段很关键。

解释器没有自己判断：

```text
SKU-A 是不是高风险？
要不要补货？
补多少？
```

它是复用已有组件：

```text
InventoryRiskDetector = 得到风险告警
RuleBasedPlanner = 得到补货建议
```

变量含义：

```text
alerts = 当前上下文里所有风险告警
alert = 当前 SKU 对应的那条告警
actions = 根据这条告警生成的动作建议
action = 当前 SKU 的第一个动作建议
```

这里把 context 也传给 Planner，意思是：

```text
解释器拿到的建议动作，和 tick 里的建议动作用的是同一套补货计算。
所以 explain 看到的建议补货量、供应商和供应缺口，不是单独写出来的解释文案。
```

为什么要复用？

```text
这样 tick 和 explain 不会出现矛盾。
tick 看到高风险，explain 也会基于同一个 Detector 结果解释高风险。
```

### 第 46-49 行：判断是否需要审批

```python
requires_approval = False
if action is not None:
    decision = GuardrailPolicy().check(action)
    requires_approval = decision.requires_approval
```

意思是：

```text
如果有补货建议，就拿这个建议去问安全护栏：
这个动作需不需要人工批准？
```

变量含义：

```text
requires_approval = 最终是否需要审批
decision = GuardrailPolicy 返回的安全检查结果
decision.requires_approval = 安全护栏判断出的审批要求
```

目前补货动作一定需要审批，所以结果是：

```text
requires_approval = True
```

### 第 51-67 行：准备中文描述

```python
severity_label = "高风险" if alert and alert.severity == "high" else "风险"
if alert is None:
    severity_label = "暂无高风险"
```

意思是：

```text
把程序里的英文风险等级转成人能看的中文。
```

例如：

```text
high = 高风险
没有 alert = 暂无高风险
```

接着：

```python
stockout_text = f"预计 {days_until_stockout:.1f} 天后断货"
gap_text = f"供应缺口约 {risk_gap_days:.1f} 天"
```

会生成：

```text
预计 2.0 天后断货
供应缺口约 14.0 天
```

然后：

```python
action_text = (
    f"建议创建补货任务 {action.action_id}，执行前需要人工审批。"
    if action is not None and requires_approval
    else "当前没有生成补货 action。"
)
```

意思是：

```text
如果有动作建议并且需要审批，就告诉用户建议动作编号。
如果 action.params 里有供应商和建议补货量，还会告诉用户建议向哪个供应商补多少。
如果已经有 pending 补货任务，就告诉用户已有任务，不重复生成新的补货 action。
否则告诉用户当前没有补货 action。
```

这里的 action 是 ActionProposal（动作建议）。

### 第 68-75 行：拼最终解释文本

```python
explanation_text = (
    f"{sku} 是{severity_label}库存项。"
    f"当前可用库存 {available}，日均销量 {product.daily_sales:g}，"
    f"{stockout_text}，补货预计需要 {lead_time_days} 天，{gap_text}。"
    f"{action_text}"
)
```

最后拼出来类似：

```text
SKU-A 是高风险库存项。
当前可用库存 20，日均销量 10，
预计 2.0 天后断货，补货预计需要 16 天，
供应缺口约 14.0 天。
建议向 SUP-1（Demo Supplier One）补货 200 件，
创建补货任务 ACT-RESTOCK-SKU-A，执行前需要人工审批。
供应商当前库存不足，仍有 10 件缺口，审批时需要人工确认替代方案。
```

如果你已经 approve 过 SKU-A，它会更像这样：

```text
已有待处理补货任务 TASK-ACT-RESTOCK-SKU-A，
当前不重复生成新的补货 action。
```

注意：

```text
默认不接 LLM（Large Language Model，大语言模型）。
不加 --llm 时，解释文本由确定性字段拼出来，不是模型自由生成。
加 --llm 时，LLM 只能润色这段解释文字，不能改变库存、销量、补货量、供应商和审批结论。
```

### 第 77-93 行：返回结构化结果

```python
return InventoryExplanation(
    sku=sku,
    severity=alert.severity if alert else None,
    on_hand=on_hand,
    in_transit=in_transit,
    available_stock=available,
    daily_sales=product.daily_sales,
    days_until_stockout=days_until_stockout,
    lead_time_days=lead_time_days,
    risk_gap_days=risk_gap_days,
    recommended_action_id=action.action_id if action else None,
    suggested_quantity=action_params.get("suggested_quantity"),
    target_stock=action_params.get("target_stock"),
    supplier_code=action_params.get("supplier_code"),
    supplier_name=action_params.get("supplier_name"),
    supplier_limited=bool(action_params.get("supplier_limited", False)),
    unfilled_quantity=int(action_params.get("unfilled_quantity", 0)),
    pending_task_id=pending_task_id,
    pending_task_status=pending_task_status,
    requires_approval=requires_approval,
    evidence=action.evidence if action else (alert.evidence if alert else []),
    explanation=explanation_text,
)
```

它不是只返回一段文字，而是返回一个对象。

对象里有：

```text
sku = SKU-A
severity = high
on_hand = 20
in_transit = 0
available_stock = 20
daily_sales = 10
days_until_stockout = 2.0
lead_time_days = 16
risk_gap_days = 14.0
recommended_action_id = ACT-RESTOCK-SKU-A
suggested_quantity = 200
target_stock = 230
supplier_code = SUP-1
supplier_name = Demo Supplier One
supplier_limited = True
unfilled_quantity = 10
pending_task_id = TASK-ACT-RESTOCK-SKU-A，如果已有待处理任务
pending_task_status = pending，如果已有待处理任务
requires_approval = True
evidence = 证据列表
explanation = 最终解释文字
```

为什么要这样做？

```text
因为以后可以：

CLI 打印这些字段
测试检查这些字段
LLM 用这些字段润色解释
前端展示这些字段
eval 验证这些字段
```

一句话总结 `explainer.py`：

```text
解释器 = 把库存数据 + 风险告警 + 补货建议 + 审批判断，
组装成一个“为什么有风险”的解释对象。

它不做决策，只解释已有决策。
```

---

## 12. `registry.py` 和 `ops_tasks.py`：approve 后怎么真正写任务

这两个文件要一起看。

```text
registry.py = 工具注册表，决定 action_type 对应哪个工具函数
ops_tasks.py = 真正创建补货任务的工具函数
```

### 9.1 `registry.py` 第 9-19 行：`ToolResult` 是工具执行结果

文件路径：

```text
ecommerce_ops_agent/tools/registry.py
```

```python
class ToolResult(BaseModel):
    success: bool
    message: str
    output: dict = Field(default_factory=dict)
```

意思是：

```text
工具执行完以后，统一返回 ToolResult。
```

字段含义：

```text
success = 是否执行成功
message = 给用户看的执行结果
output = 给程序继续使用的结构化数据
```

例如补货任务创建成功后：

```text
success = True
message = 已创建补货任务 TASK-ACT-RESTOCK-SKU-A
output = {"task_id": "TASK-ACT-RESTOCK-SKU-A"}
```

### 9.2 `registry.py` 第 22-30 行：注册工具白名单

```python
class ToolRegistry:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._tools = {
            "create_restock_task": create_restock_task,
        }
```

意思是：

```text
创建一个工具注册表。
只把允许执行的工具放进 self._tools。
```

变量含义：

```text
db_path = 数据库路径
self.db_path = 保存数据库路径
self._tools = 工具白名单字典
"create_restock_task" = 动作类型
create_restock_task = 真正要调用的 Python 函数
```

为什么要有 ToolRegistry？

```text
因为 Agent 不能根据字符串随便调用任意函数。
它只能执行注册表里明确允许的工具。
```

### 9.3 `registry.py` 第 32-39 行：执行已批准动作

```python
def execute(self, action: ActionProposal) -> ToolResult:
    tool = self._tools.get(action.action_type)
    if tool is None:
        return ToolResult(success=False, message=f"工具 {action.action_type} 未注册")
    return tool(self.db_path, action)
```

意思是：

```text
拿 action.action_type 去工具白名单里找对应函数。
找到了就执行。
找不到就返回失败。
```

变量含义：

```text
action = 已经被用户 approve 的动作建议
action.action_type = 动作类型
tool = 对应的工具函数
```

例如：

```text
action.action_type = create_restock_task
tool = create_restock_task 函数
```

最后：

```python
return tool(self.db_path, action)
```

意思是：

```text
调用 create_restock_task(db_path, action)。
```

这就是从“动作建议”进入“真正执行工具”的位置。

### 9.4 `ops_tasks.py` 第 9-17 行：创建补货任务入口

文件路径：

```text
ecommerce_ops_agent/tools/ops_tasks.py
```

```python
def create_restock_task(db_path: Path, action: ActionProposal):
    from ecommerce_ops_agent.tools.registry import ToolResult

    task_id = f"TASK-{action.action_id}"
```

意思是：

```text
这个函数把已经批准的补货建议写成 OpsTask。
```

参数含义：

```text
db_path = 数据库路径
action = 已批准的 ActionProposal（动作建议）
```

变量含义：

```text
task_id = 任务编号
```

例如：

```text
action.action_id = ACT-RESTOCK-SKU-A
task_id = TASK-ACT-RESTOCK-SKU-A
```

### 9.5 `ops_tasks.py` 第 20-27 行：构造 OpsTask

```python
task = OpsTask(
    task_id=task_id,
    task_type="restock",
    sku=str(action.params["sku"]),
    status="pending",
    payload_json=json.dumps(action.params, ensure_ascii=False),
    source_ref=",".join(item.source_ref for item in action.evidence),
)
```

意思是：

```text
根据 action 里的参数，创建一个 OpsTask（运营任务）对象。
```

字段含义：

```text
task_id = 任务编号
task_type = 任务类型，这里是 restock（补货）
sku = 要补货的商品编码
status = 任务状态，pending 表示待处理
payload_json = 动作参数的 JSON 字符串
source_ref = 证据来源
```

这里的 `payload_json` 可能是：

```json
{
  "sku": "SKU-A",
  "suggested_quantity": 200,
  "target_stock": 230,
  "supplier_code": "SUP-1",
  "supplier_limited": true,
  "unfilled_quantity": 10
}
```

为什么要保存 `source_ref`？

```text
以后回看这个补货任务时，可以知道它来自哪条库存证据。
```

### 9.6 `ops_tasks.py` 第 28-35 行：写入数据库并返回结果

```python
with get_session(db_path) as session:
    session.add(task)
    session.commit()

return ToolResult(
    success=True,
    message=f"已创建补货任务 {task_id}",
    output={"task_id": task_id},
)
```

意思是：

```text
打开数据库会话。
把 task 写进去。
提交事务。
返回工具执行成功。
```

真正写数据库的是：

```python
session.add(task)
session.commit()
```

这也是当前版本创建补货任务的最终位置。

一句话总结 `registry.py` 和 `ops_tasks.py`：

```text
approve 找到动作建议后，
ToolRegistry 根据 action_type 找到白名单工具，
create_restock_task 把这个建议写成 OpsTask。
```

---

## 新增：`shell.py`：Agent 统一入口怎么决定走哪条能力

文件路径：

```text
ecommerce_ops_agent/agent/shell.py
```

`shell.py` 可以理解成：

```text
它不负责判断库存风险，也不负责执行补货工具。
它先判断用户给的目标 goal 当前能不能做。
如果能做，就把目标交给 AgentRuntime。
如果不能做，就明确报错，不创建错误的 AgentRun。
```

入口是这一句：

```python
AgentShell(db_path, trace_path).run(goal)
```

意思是：

```text
给我数据库路径 db_path
给我运行记录路径 trace_path
再给我一个目标 goal
我先判断这个目标能不能执行
如果能执行，我返回 AgentShellResult
```

整体流程：

```text
1. 接收目标 goal
2. 调用 GoalRouter.route(goal)
3. 判断目标是不是库存巡检类目标
4. 如果不支持，抛出 ValueError，并且不创建 AgentRun
5. 如果支持，调用 AgentRuntime.start_run(goal)
6. 把目标、路由结果和 AgentRun 打包返回
```

### `GoalRoute`：路由结果

```python
class GoalRoute(BaseModel):
    intent: str
    supported: bool
    reason: str = ""
```

意思是：

```text
GoalRoute = 目标路由结果。
它回答三个问题：

intent = 这个目标被识别成什么意图
supported = 当前版本支不支持这个目标
reason = 为什么这样判断
```

例如你输入：

```text
检查库存并提出补货建议
```

它会返回：

```text
intent = inventory_check（库存巡检）
supported = true（支持）
reason = 识别为库存巡检目标。
```

如果你输入：

```text
帮我处理退款
```

它会返回不支持，然后 AgentShell 报错：

```text
暂不支持目标：帮我处理退款。当前只支持库存巡检目标。
```

### `AgentShellResult`：统一入口返回值

```python
class AgentShellResult(BaseModel):
    goal: str
    route: GoalRoute
    run: AgentRunView | None = None
```

意思是：

```text
AgentShellResult = AgentShell 的返回结果。
它不是只返回一段文字，而是返回结构化对象。
```

里面有：

```text
goal = 用户原始目标
route = GoalRouter 的判断结果
run = AgentRuntime 创建出来的 AgentRun；如果目标不支持，就不会有 run
```

为什么要这样做？

```text
CLI 可以打印 Route 和 Run。
API 可以把 route 和 run 一起返回给前端。
测试可以检查 intent、status、action_ids。
以后增加订单、退款、报告等能力时，可以继续扩展 route。
```

### `GoalRouter.route`：怎么判断目标

```python
def route(self, goal: str) -> GoalRoute:
    cleaned_goal = goal.strip()
    if not cleaned_goal:
        return GoalRoute(intent="unknown", supported=False, reason="目标不能为空。")

    inventory_keywords = ("库存", "补货", "断货", "SKU", "sku", "巡检")
    if any(keyword in cleaned_goal for keyword in inventory_keywords):
        return GoalRoute(
            intent="inventory_check",
            supported=True,
            reason="识别为库存巡检目标。",
        )
```

意思是：

```text
cleaned_goal = 去掉前后空格后的目标
inventory_keywords = 当前认为属于库存巡检的关键词
any(...) = 只要命中一个关键词，就认为是库存巡检目标
```

当前它是规则版，不是 LLM 版。

这意味着：

```text
稳定、可测试、不会乱猜。
但也不聪明，只能识别已经写进去的关键词。
```

### `AgentShell.run`：真正的统一入口

```python
def run(self, goal: str) -> AgentShellResult:
    route = self.router.route(goal)
    if not route.supported:
        raise ValueError(f"暂不支持目标：{goal}。{route.reason}")

    run = AgentRuntime(db_path=self.db_path, trace_path=self.trace_path).start_run(goal=goal)
    return AgentShellResult(goal=goal, route=route, run=run)
```

意思是：

```text
先拿目标去问 GoalRouter。
如果不支持，就直接报错。
如果支持，就交给 AgentRuntime 创建 AgentRun。
最后把 goal、route、run 一起返回。
```

这段代码的重点是：

```text
AgentShell 不判断库存风险。
AgentShell 只判断目标该不该进入库存巡检链路。
真正的库存观察、风险检测、动作计划和审批暂停，仍然由 AgentRuntime 负责。
```

一句话总结：

```text
shell.py = 当前 Agent 的前门。
它让用户和外部系统不再直接碰 Runtime，而是先把目标交给 Agent。
```

---

## 13. `runtime.py`：新版 AgentRun 怎么暂停和恢复

文件路径：

```text
ecommerce_ops_agent/agent/runtime.py
```

`runtime.py` 可以理解成：

```text
它是当前版本最像“真正 Agent”的地方。
它不只是返回一次命令结果，而是把一次目标执行保存成 Run，
每一步都落库，遇到审批就暂停，审批后可以继续执行。
```

入口主要有三个：

```python
AgentRuntime(db_path, trace_path).start_run(goal)
AgentRuntime(db_path, trace_path).get_run(run_id)
AgentRuntime(db_path, trace_path).get_events(run_id)
AgentRuntime(db_path, trace_path).approve_run(run_id, action_id)
```

意思是：

```text
start_run = 开始一次 Agent 运行
get_run = 查看一次 Agent 运行
get_events = 查看一次 Agent 运行的事件流
approve_run = 批准动作，并恢复这次 Agent 运行
```

### `AgentRunStatus`：运行状态机

```python
class AgentRunStatus:
    CREATED = "created"
    RUNNING = "running"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
```

意思是：

```text
AgentRunStatus 把运行状态集中成固定名字。
不要在代码里到处手写 "running"、"completed"。
```

当前主流程是：

```text
created（已创建）
  -> running（运行中）
  -> waiting_for_approval（等待审批）
  -> approved（已批准）
  -> executing（执行工具中）
  -> completed（已完成）
```

如果工具执行失败，会进入：

```text
executing -> failed（失败）
```

为什么要有状态机？

```text
因为 AgentRun 不是一次性函数返回。
它会暂停、等待用户审批、再恢复。
状态机能防止 completed 的运行被重复执行，也能防止跳过审批直接执行。
```

### `AgentRunView` 和 `AgentRunStepView`

```python
class AgentRunStepView(BaseModel):
    step_name: str
    status: str
    summary: str = ""
    payload: dict = Field(default_factory=dict)
```

意思是：

```text
AgentRunStepView 是给外部看的“一步”。
它不是数据库表，而是返回给 CLI/API 的结构化对象。
```

字段含义：

```text
step_name = 步骤名，例如 observe_inventory
status = 步骤状态，例如 completed 或 waiting
summary = 给人看的摘要
payload = 给程序看的详细数据
```

再看：

```python
class AgentRunView(BaseModel):
    run_id: str
    goal: str
    status: str
    action_ids: list[str] = Field(default_factory=list)
    steps: list[AgentRunStepView] = Field(default_factory=list)
```

意思是：

```text
AgentRunView 是给外部看的“整次运行”。
它把运行编号、目标、状态、动作建议和步骤列表放在一起。
```

字段含义：

```text
run_id = 运行编号，例如 RUN-xxxxxxxxxxxx
goal = 用户输入的目标，例如 检查库存并提出补货建议
status = 当前运行状态，例如 waiting_for_approval 或 completed
action_ids = 这次运行生成的动作建议编号
steps = 这次运行已经走过的步骤
approved_action_id = 已批准的动作编号
tool_result_success = 工具执行是否成功
result = 这次运行的完整结构化结果
```

为什么要有 View？

```text
数据库表保存的是字符串和 JSON。
CLI/API 更适合拿结构化对象。
所以 runtime.py 会把数据库记录转换成 AgentRunView。
```

还有一个给事件流用的 View：

```python
class AgentRunEventView(BaseModel):
    event_type: str
    status: str
    summary: str = ""
    payload: dict = Field(default_factory=dict)
```

意思是：

```text
AgentRunEventView 是给 events 命令和 API /events 用的事件对象。
它把数据库里的 step_name 换成 event_type。
```

字段含义：

```text
event_type = 事件类型，例如 observe_inventory
status = 这件事完成了、等待中，还是失败了
summary = 给人看的简短说明
payload = 给程序看的结构化细节
```

### `__init__`：保存数据库路径和运行记录路径

```python
def __init__(self, db_path: Path, trace_path: Path) -> None:
    self.db_path = db_path
    self.trace_path = trace_path
    self.trace = TraceLogger(trace_path)
```

意思是：

```text
创建 AgentRuntime 时，要告诉它：
去哪个数据库读写数据；
把 trace 运行记录写到哪里。
```

变量含义：

```text
db_path = SQLite 数据库路径
trace_path = JSONL 运行记录路径
self.trace = 运行记录器
```

### `start_run`：开始一次 AgentRun

```python
def start_run(self, goal: str) -> AgentRunView:
    run_id = f"RUN-{uuid4().hex[:12].upper()}"
    self._save_run(run_id=run_id, goal=goal, status=AgentRunStatus.CREATED, result={})
    self._transition_run(run_id=run_id, next_status=AgentRunStatus.RUNNING)
```

意思是：

```text
用户给一个目标 goal。
系统生成一个 RUN 开头的运行编号。
先把这次运行保存到数据库，状态是 created。
再通过 _transition_run 推进到 running。
```

变量含义：

```text
goal = 用户目标，例如 检查库存并提出补货建议
run_id = 运行编号，例如 RUN-A1B2C3D4E5F6
status = 当前状态
result = 运行结果，刚开始还是空字典
```

这时 result 里会有：

```text
status_history = ["created", "running"]
```

它的作用是记录这次运行经历过哪些状态。

接下来：

```python
context = DataGateway(self.db_path).load_inventory_context()
self._append_step(
    run_id=run_id,
    step_name="observe_inventory",
    status="completed",
    summary=f"读取 {len(context.products)} 个 SKU 的库存上下文。",
    payload={"scanned_skus": len(context.products)},
)
```

意思是：

```text
先读取库存上下文。
然后把 observe_inventory 这一步写进数据库。
```

这一步的变量：

```text
context = InventoryContext，库存判断需要的一整包数据
context.products = 商品列表
payload.scanned_skus = 扫描到几个商品
```

后面三步类似：

```python
alerts = InventoryRiskDetector().detect(context)
actions = RuleBasedPlanner().plan(alerts, context)
guarded_actions = self._guard_actions(actions)
```

意思是：

```text
Detector 生成风险告警。
Planner 生成动作建议。
Guardrail 过滤动作并标记是否需要审批。
```

这三步会分别写入：

```text
detect_risk
plan_action
check_guardrail
```

如果有需要审批的动作：

```python
if guarded_actions:
    self._append_step(
        run_id=run_id,
        step_name="wait_for_approval",
        status="waiting",
        summary="动作建议需要人工审批，运行暂停。",
        payload={"action_ids": result["action_ids"]},
    )
    self._transition_run(
        run_id=run_id,
        next_status=AgentRunStatus.WAITING_FOR_APPROVAL,
        result_updates=result,
    )
```

意思是：

```text
只要有动作建议，就先暂停。
暂停状态叫 waiting_for_approval。
动作建议保存在 result_json 里，后面 approve_run 会从这里找回来。
```

这一步之后，status_history 会变成：

```text
created -> running -> waiting_for_approval
```

注意：

```text
start_run 不执行工具。
start_run 不创建 OpsTask。
它只是把 Agent 运行推进到“等待人工审批”。
```

一句话总结 `start_run`：

```text
start_run = 创建 RUN，按步骤观察/检测/计划/检查，
如果需要审批就暂停，并把动作建议存起来。
```

### `approve_run`：审批后恢复执行

```python
def approve_run(self, run_id: str, action_id: str) -> AgentRunView:
    run = self._load_run_record(run_id)
    if run.status != AgentRunStatus.WAITING_FOR_APPROVAL:
        raise ValueError(f"运行 {run_id} 当前状态不是 waiting_for_approval")
```

意思是：

```text
先找到这次运行。
只有状态是 waiting_for_approval 的运行，才允许审批恢复。
```

变量含义：

```text
run_id = 运行编号
action_id = 要批准的动作编号
run = 数据库里的 AgentRunRecord
```

为什么要检查状态？

```text
如果运行已经 completed，就不能再重复 approve。
如果运行不存在，也不能凭空执行工具。
```

接下来：

```python
result = json.loads(run.result_json or "{}")
action_data = next(
    (item for item in result.get("actions", []) if item["action_id"] == action_id),
    None,
)
```

意思是：

```text
从之前暂停时保存的 result_json 里，找到这次要批准的 action。
```

这里很关键：

```text
approve_run 不是重新随便生成一个动作。
它用的是这次 Run 暂停时保存下来的动作建议。
```

找到 action 后：

```python
action = ActionProposal.model_validate(action_data)
self._transition_run(run_id=run_id, next_status=AgentRunStatus.APPROVED)
self._transition_run(run_id=run_id, next_status=AgentRunStatus.EXECUTING)
tool_result = ToolRegistry(self.db_path).execute(action)
```

意思是：

```text
把 JSON 数据恢复成 ActionProposal 对象。
先把状态推进到 approved。
再把状态推进到 executing。
交给 ToolRegistry 执行白名单工具。
```

当前这个工具会：

```text
创建 TASK-ACT-RESTOCK-SKU-A 这样的 OpsTask。
```

然后 runtime 会追加步骤：

```text
execute_tool = 工具执行结果
record_result = 运行结果已记录
```

最后：

```python
self._transition_run(
    run_id=run_id,
    next_status=AgentRunStatus.COMPLETED if tool_result.success else AgentRunStatus.FAILED,
    result_updates=result,
)
return self.get_run(run_id)
```

意思是：

```text
如果工具成功，把这次运行状态改成 completed。
如果工具失败，把这次运行状态改成 failed。
再返回最新的 AgentRunView。
```

审批成功后的 status_history 是：

```text
created -> running -> waiting_for_approval -> approved -> executing -> completed
```

一句话总结 `approve_run`：

```text
approve_run = 找到暂停的 RUN，
找到其中一个 action，
通过 ToolRegistry 执行，
记录执行步骤，
把 RUN 标记完成。
```

### `get_run`：查看一次运行

```python
def get_run(self, run_id: str) -> AgentRunView:
    run = self._load_run_record(run_id)
    result = json.loads(run.result_json or "{}")
```

意思是：

```text
根据 run_id 找到这次运行。
把 result_json 从字符串转回字典。
```

然后：

```python
steps = session.exec(
    select(AgentRunStepRecord).where(AgentRunStepRecord.run_id == run_id)
).all()
```

意思是：

```text
读取这次运行的所有步骤记录。
```

最后返回：

```text
AgentRunView(
  run_id,
  goal,
  status,
  action_ids,
  approved_action_id,
  tool_result_success,
  result,
  steps
)
```

一句话总结 `get_run`：

```text
get_run = 把数据库里的 RUN 和步骤记录，组装成 CLI/API 能展示的对象。
```

### `get_events`：查看运行事件流

```python
def get_events(self, run_id: str) -> list[AgentRunEventView]:
    self._load_run_record(run_id)
    with get_session(self.db_path) as session:
        steps = session.exec(
            select(AgentRunStepRecord)
            .where(AgentRunStepRecord.run_id == run_id)
            .order_by(AgentRunStepRecord.id)
        ).all()
```

意思是：

```text
先确认这个 run_id 存在。
再按写入顺序读取这次运行的所有步骤记录。
```

接着：

```python
return [
    AgentRunEventView(
        event_type=step.step_name,
        status=step.status,
        summary=step.summary,
        payload=json.loads(step.payload_json or "{}"),
    )
    for step in steps
]
```

意思是：

```text
把每条 AgentRunStepRecord 转成 AgentRunEventView。
step_name 变成 event_type。
payload_json 从 JSON 字符串变回字典。
```

为什么要单独做 `get_events`？

```text
status 适合看“当前运行状态”。
events 适合看“运行过程日志”。
以后前端可以用 events 做时间线，而不用自己解析 steps。
```

一句话总结：

```text
get_events = 把一次 Run 的步骤记录，转换成更适合展示的事件流。
```

### `_transition_run`：统一推进状态

```python
allowed = ALLOWED_STATUS_TRANSITIONS.get(run.status, set())
if next_status not in allowed:
    raise ValueError(f"非法状态迁移：{run.status} -> {next_status}")
```

意思是：

```text
先查当前状态允许去哪些下一个状态。
如果 next_status 不在允许列表里，就直接报错。
```

例如允许：

```text
created -> running
running -> waiting_for_approval
waiting_for_approval -> approved
approved -> executing
executing -> completed
```

不允许：

```text
created -> executing
completed -> executing
waiting_for_approval -> completed
```

后面这段：

```python
history = result.setdefault("status_history", [])
if not history:
    history.append(run.status)
history.append(next_status)
run.status = next_status
```

意思是：

```text
把新状态追加到 status_history。
再把 run.status 改成新状态。
```

为什么要忽略 result_updates 里的 status_history？

```text
因为 result_updates 可能来自旧的 result_json。
如果直接覆盖，会把前面已经追加过的状态历史冲掉。
所以 _transition_run 只接受业务结果字段，不接受外部覆盖 status_history。
```

一句话总结：

```text
_transition_run = AgentRun 状态变化的唯一入口。
它负责防止非法跳步，并保留完整状态历史。
```

### `_guard_actions`：过滤已有任务和安全检查

```python
pending_tasks_by_sku = self._load_pending_restock_tasks_by_sku()
guardrail = GuardrailPolicy()
guarded_actions = []
```

意思是：

```text
先查出当前有哪些 SKU 已经有 pending 补货任务。
再创建安全护栏。
最后准备一个通过检查的动作列表。
```

后面：

```python
if action.target_ref in pending_tasks_by_sku:
    continue
decision = guardrail.check(action)
if decision.allowed:
    action.requires_approval = decision.requires_approval
    guarded_actions.append(action)
```

意思是：

```text
如果某个 SKU 已经有待处理补货任务，就不重复生成动作。
如果没有重复任务，就检查这个 action 是否在白名单里、是否需要审批。
```

一句话总结 `runtime.py`：

```text
runtime.py = 当前 Agent 的运行时。
它负责把一次目标执行拆成步骤、保存状态、输出事件流、等待审批、审批后恢复执行。
```

---

## 14. `api.py`：外部接口怎么调用 Agent

文件路径：

```text
ecommerce_ops_agent/api.py
```

`api.py` 可以理解成：

```text
它不是新的业务逻辑。
它只是把 AgentShell、AgentRuntime、AgentWorker、Inbox 和任务函数包装成 HTTP API。
```

入口是：

```python
def create_api_app(db_path: Path, trace_path: Path, api_token: str | None = None) -> FastAPI:
```

意思是：

```text
给我数据库路径 db_path。
给我 trace 路径 trace_path。
如果传了 api_token，就启用本地 API token 鉴权。
我返回一个 FastAPI app。
```

为什么要这样写？

```text
测试可以传临时数据库。
以后服务启动时可以传正式数据库路径。
这比把路径写死在全局变量里更容易测试。
```

### `require_auth`：API token 检查

```python
def require_auth(x_agent_token: str | None = Header(default=None, alias="X-Agent-Token")) -> None:
    if api_token and x_agent_token != api_token:
        raise HTTPException(status_code=401, detail="Invalid or missing API token")
```

意思是：

```text
如果 create_api_app 没有传 api_token，就不检查 token。
如果传了 api_token，请求头必须带 X-Agent-Token。
请求头里的值必须和 api_token 一样。
不一样就返回 401。
```

这里的变量：

```text
api_token = Agent 服务端配置的访问令牌
x_agent_token = HTTP 请求头 X-Agent-Token 传进来的值
401 = 未授权
```

注意：`/health` 不走这个检查，方便部署环境做最基础的存活检查。`/ready` 和其他业务接口会走这个检查。

### 请求对象

```python
class RunAgentRequest(BaseModel):
    goal: str

class CreateRunRequest(BaseModel):
    goal: str

class TriggerRunRequest(BaseModel):
    goal: str = DEFAULT_WORKER_GOAL
    force: bool = False

class ApproveRunRequest(BaseModel):
    action_id: str
```

意思是：

```text
POST /agent/run 需要 JSON 里有 goal，会先走 AgentShell。
POST /agent/runs 需要 JSON 里有 goal。
POST /agent/runs/trigger 可以不传 JSON；传的话可以覆盖 goal 或 force。
POST /agent/runs/{run_id}/approve 需要 JSON 里有 action_id。
POST /tasks/{task_id}/complete 需要 JSON 里有 actual_quantity 和 note。
POST /tasks/{task_id}/cancel 需要 JSON 里有 reason。
```

例如：

```json
{"goal": "检查库存并提出补货建议"}
```

和：

```json
{"action_id": "ACT-RESTOCK-SKU-A"}
```

### `/ready`：就绪检查

```python
@app.get("/ready")
def ready(_auth: None = Depends(require_auth)) -> dict:
    with get_session(db_path) as session:
        session.exec(select(WorkerJobRecord)).first()
    return {"status": "ready", "database": "ok", "config": "ok"}
```

意思是：

```text
ready 不只是说程序活着。
它会尝试访问数据库。
如果数据库访问失败，就返回 503。
```

这里的 `_auth` 没有在函数体里使用。
它的作用是让 FastAPI 先执行 `require_auth`。
所以配置了 api_token 后，调用 `/ready` 也要带 `X-Agent-Token`。

### `/agent/run`：统一 Agent 入口

```python
@app.post("/agent/run")
def run_agent(request: RunAgentRequest, _auth: None = Depends(require_auth)) -> dict:
    return AgentShell(db_path=db_path, trace_path=trace_path).run(request.goal).model_dump()
```

意思是：

```text
收到 HTTP 请求。
取出 request.goal。
先交给 AgentShell。
AgentShell 先让 GoalRouter 判断目标。
如果目标支持，再调用 AgentRuntime.start_run。
最后把 route 和 run 一起返回。
```

这和 CLI 的 `agent "检查库存并提出补货建议"` 是同一条链路。

### `/agent/runs`：创建一次运行

```python
@app.post("/agent/runs")
def create_run(request: CreateRunRequest) -> dict:
    return AgentRuntime(db_path=db_path, trace_path=trace_path).start_run(
        goal=request.goal
    ).model_dump()
```

意思是：

```text
收到 HTTP 请求。
取出 request.goal。
调用 AgentRuntime.start_run。
把结果转成 dict 返回。
```

这和 CLI 的 `run-goal` 是同一件事。

### `/agent/runs/trigger`：后台触发一次检查

```python
@app.post("/agent/runs/trigger")
def trigger_run(request: TriggerRunRequest | None = None) -> dict:
    request = request or TriggerRunRequest()
    return AgentWorker(db_path=db_path, trace_path=trace_path).trigger_once(
        goal=request.goal,
        force=request.force,
    ).model_dump()
```

意思是：

```text
收到 HTTP 请求。
如果没有请求体，就使用默认 goal 和 force=false。
然后调用 AgentWorker.trigger_once。
```

这和 CLI 的 `trigger` 是同一件事。

### `/agent/runs/latest`：查看最近一次运行

```python
@app.get("/agent/runs/latest")
def latest_run() -> dict:
    return AgentRuntime(db_path=db_path, trace_path=trace_path).get_latest_run().model_dump()
```

意思是：

```text
不需要传 run_id。
直接返回最近一次 AgentRun。
```

### `/agent/inbox`：查看待处理中心

```python
@app.get("/agent/inbox")
def get_inbox() -> dict:
    return get_agent_inbox(db_path).model_dump()
```

意思是：

```text
返回等待审批的 AgentRun 和 pending 任务。
```

### `/agent/schedule`：查看和修改调度状态

```python
@app.get("/agent/schedule")
def get_schedule() -> dict:
    return AgentScheduler(db_path=db_path, trace_path=trace_path).get_schedule().model_dump()

@app.put("/agent/schedule")
def update_schedule(request: UpdateScheduleRequest) -> dict:
    return AgentScheduler(db_path=db_path, trace_path=trace_path).update_schedule(
        enabled=request.enabled,
        interval_seconds=request.interval_seconds,
        goal=request.goal,
    ).model_dump()
```

意思是：

```text
GET /agent/schedule = 看当前调度状态。
PUT /agent/schedule = 修改是否启用、检查间隔、默认目标。
```

返回里最重要的是：

```text
enabled = 是否启用自动调度
interval_seconds = 间隔秒数
goal = 调度触发时使用的目标
next_run_at = 下次运行时间
last_run_at = 上次运行时间
```

暂停、恢复、立即运行：

```python
@app.post("/agent/schedule/pause")
def pause_schedule() -> dict:
    return AgentScheduler(...).pause().model_dump()

@app.post("/agent/schedule/resume")
def resume_schedule() -> dict:
    return AgentScheduler(...).resume().model_dump()

@app.post("/agent/schedule/run-now")
def run_schedule_now(request: RunScheduleNowRequest | None = None) -> dict:
    return AgentScheduler(...).run_now(force=request.force).model_dump()
```

一句话理解：

```text
schedule API = 外部系统控制 Agent 自动运行的开关和节奏。
它不是审批接口，也不会直接创建 OpsTask。
它最多触发出一个等待审批的 AgentRun。
```

### `/agent/worker/status`：查看最近一次后台任务

```python
@app.get("/agent/worker/status")
def get_worker_status(_auth: None = Depends(require_auth)) -> dict:
    recent_jobs = _list_worker_jobs(db_path=db_path, limit=5)
    latest_job = recent_jobs[0] if recent_jobs else None
    return {
        "latest_job": _job_to_dict(latest_job) if latest_job is not None else None,
        "recent_jobs": [_job_to_dict(job) for job in recent_jobs],
    }
```

意思是：

```text
读取最近 5 次 WorkerJobRecord。
第一条是 latest_job。
recent_jobs 可以看最近几次后台触发的历史。
```

`latest_job` 里会看到：

```text
job_id = 后台任务 ID
trigger_type = manual / retry
status = started / completed / skipped / failed
run_id = 这次 job 创建出来的 AgentRun ID
skipped_reason = 为什么跳过
error_message = 为什么失败
retry_count = 当前是第几次重试
retry_of_job_id = 如果这是 retry job，它重试的是哪条旧 job
```

### `/agent/worker/jobs`：查看 worker job 历史

```python
@app.get("/agent/worker/jobs")
def get_worker_jobs(limit: int = 10) -> dict:
    return {"jobs": [_job_to_dict(job) for job in _list_worker_jobs(...)]}
```

意思是：

```text
返回最近 N 次后台任务运行记录。
默认 limit 是 10。
最大限制为 100，避免一次返回太多。
```

### `/agent/worker/jobs/{job_id}/retry`：重试失败后台任务

```python
@app.post("/agent/worker/jobs/{job_id}/retry")
def retry_worker_job(job_id: str, _auth: None = Depends(require_auth)) -> dict:
    return AgentWorker(db_path=db_path, trace_path=trace_path).retry_failed_job(job_id).model_dump()
```

意思是：

```text
从 URL 里拿到 job_id。
调用 AgentWorker.retry_failed_job。
如果旧 job 是 failed，就创建新的 retry job。
如果旧 job 不是 failed，就返回错误。
```

### `/agent/runs/{run_id}`：查看运行

```python
@app.get("/agent/runs/{run_id}")
def get_run(run_id: str) -> dict:
    return AgentRuntime(db_path=db_path, trace_path=trace_path).get_run(run_id).model_dump()
```

意思是：

```text
根据 URL 里的 run_id。
调用 AgentRuntime.get_run。
返回这次运行的状态和步骤。
```

这和 CLI 的 `run-status` 是同一件事。

### `/agent/runs/{run_id}/events`：查看运行事件

```python
@app.get("/agent/runs/{run_id}/events")
def get_run_events(run_id: str) -> dict:
    events = AgentRuntime(db_path=db_path, trace_path=trace_path).get_events(run_id)
    return {
        "run_id": run_id,
        "events": [event.model_dump() for event in events],
    }
```

意思是：

```text
根据 URL 里的 run_id。
调用 AgentRuntime.get_events。
把每个事件转成 dict。
最后返回 run_id 和 events 列表。
```

这和 CLI 的 `events` 是同一件事。

它返回的大概是：

```json
{
  "run_id": "RUN-xxxxxxxxxxxx",
  "events": [
    {"event_type": "observe_inventory", "status": "completed", "summary": "读取 3 个 SKU 的库存上下文。"},
    {"event_type": "detect_risk", "status": "completed", "summary": "发现 1 条库存风险告警。"},
    {"event_type": "wait_for_approval", "status": "waiting", "summary": "动作建议需要人工审批，运行暂停。"}
  ]
}
```

### `/agent/runs/{run_id}/approve`：审批并恢复运行

```python
@app.post("/agent/runs/{run_id}/approve")
def approve_run(
    run_id: str,
    request: ApproveRunRequest,
    x_agent_actor: str = Header(default="api", alias="X-Agent-Actor"),
    x_request_id: str | None = Header(default=None, alias="X-Request-ID"),
) -> dict:
    return AgentRuntime(db_path=db_path, trace_path=trace_path).approve_run(
        run_id=run_id,
        action_id=request.action_id,
        actor=x_agent_actor,
        source="api",
        request_id=x_request_id,
    ).model_dump()
```

意思是：

```text
根据 URL 里的 run_id。
根据请求 JSON 里的 action_id。
从请求头里读取 X-Agent-Actor 和 X-Request-ID。
调用 AgentRuntime.approve_run。
审批后恢复执行工具。
同时写 AuditLogRecord。
```

这里的变量：

```text
x_agent_actor = 操作者，例如 alice
x_request_id = 请求编号，例如 REQ-1
source = 来源，这里固定为 api
AuditLogRecord = 审计日志记录，以后可以追踪是谁批准了什么
```

这和 CLI 的 `run-approve` 是同一件事。

### `/tasks` 和任务处理接口

```python
@app.get("/tasks")
def get_tasks(status: str | None = None) -> dict:
    return list_tasks(db_path=db_path, status=status).model_dump()
```

意思是：

```text
查询当前任务列表。
可以传 status 过滤 pending、completed、cancelled。
```

完成任务：

```python
@app.post("/tasks/{task_id}/complete")
def complete(task_id: str, request: CompleteTaskRequest) -> dict:
    return complete_task(...).model_dump()
```

取消任务：

```python
@app.post("/tasks/{task_id}/cancel")
def cancel(task_id: str, request: CancelTaskRequest) -> dict:
    return cancel_task(...).model_dump()
```

这两个接口也会把 `X-Agent-Actor` 和 `X-Request-ID` 传给 app.py，写入 `AuditLogRecord`。

一句话总结 `api.py`：

```text
api.py = 把 CLI 能做的 AgentRun 和任务处理能力，
包装成外部系统可以调用的 HTTP 路由。

它不新增决策逻辑。
真正的业务仍在 AgentShell、AgentRuntime 和 app.py。
```

### `serve` 和 `api.py` 的关系

`api.py` 只负责创建 FastAPI app。

真正启动服务的是 CLI 里的 `serve`：

```python
api_app = create_api_app(
    db_path=db_path,
    trace_path=trace_path,
    api_token=config.security.api_token,
)
_run_api_server(api_app, host=host, port=port)
```

意思是：

```text
create_api_app = 组装 API 路由
_run_api_server = 用 uvicorn 把 API 跑起来
api_token = 从 config.security.api_token 读取；如果有值，就要求 X-Agent-Token
```

你实际运行：

```powershell
python -m ecommerce_ops_agent.cli serve
```

默认会启动：

```text
http://127.0.0.1:8000
```

注意：

```text
当前 API 有本地 token 鉴权。
它适合本地开发、测试和前端联调。
但它还没有完整登录、角色权限、限流和 HTTPS 部署配置。
所以仍然不适合直接裸露到公网。
```

---

## 15. `scheduler.py` / `worker.py` / `inbox.py`：调度、后台触发和待处理中心

文件路径：

```text
ecommerce_ops_agent/agent/scheduler.py
ecommerce_ops_agent/agent/worker.py
ecommerce_ops_agent/agent/inbox.py
```

这三个文件可以理解成：

```text
scheduler.py = 决定什么时候自动触发 worker
worker.py = 让 Agent 可以被后台触发，并记录每次后台触发是否成功
inbox.py = 告诉你现在有哪些事情需要人处理
```

### `AgentScheduler`

这段代码可以理解成：

```text
AgentScheduler 不负责判断库存风险，也不负责执行补货工具。
它只负责读取调度状态，并在时间到了的时候调用 AgentWorker。
```

整体流程：

```text
1. get_schedule 读取或创建 AgentScheduleRecord
2. pause 把 enabled 改成 false
3. resume 把 enabled 改成 true，并设置 next_run_at
4. run_now 立即调用 AgentWorker.trigger_once
5. run_due_once 只有 enabled=true 且 next_run_at 到期才触发
6. run_loop 在后台线程里循环调用 run_due_once
```

关键字段：

```text
enabled = 是否启用自动调度
interval_seconds = 每隔多少秒检查一次
goal = 触发 AgentShell 时使用的目标
next_run_at = 下次应该运行的时间
last_run_at = 上次运行的时间
```

一句话总结：

```text
AgentScheduler = Agent 的调度控制面。
它把“自动运行状态”从命令行循环里拿出来，写进数据库，并通过 API 暴露出来。
```

### `AgentWorker.trigger_once`

这段代码可以理解成：

```text
AgentWorker 不负责判断库存风险。
它负责“什么时候触发一次 AgentShell”。
AgentShell 再决定目标能不能进入 AgentRuntime。
同时它会记录这次触发的 job，防止并发触发，并在跳过或失败时留下原因。
```

整体流程：

```text
1. 生成一个 job_id
2. 写入 WorkerJobRecord，状态先记为 started
3. 尝试获取 WorkerLockRecord 运行锁
4. 如果拿不到锁，就把 job 标记为 skipped
5. 如果拿到锁，就查看 Inbox
6. 如果已有等待审批 Run 且没有 force，就把 job 标记为 skipped
7. 如果可以触发，就调用 AgentShell.run
8. AgentShell 再调用 AgentRuntime.start_run
9. 触发成功后，把 job 标记为 completed
10. 如果中途报错，把 job 标记为 failed
11. finally 里释放运行锁
```

入口大概是：

```python
def trigger_once(
    self,
    goal: str = DEFAULT_WORKER_GOAL,
    force: bool = False,
    trigger_type: str = "manual",
    max_retries: int = 0,
    retry_count: int = 0,
    retry_of_job_id: str | None = None,
    lock_ttl_seconds: int = 300,
) -> WorkerTriggerResult:
```

意思是：

```text
goal = 本次后台触发要交给 AgentShell 的目标
force = 是否强制触发；true 时即使已有等待审批 Run 也继续触发
trigger_type = 触发类型，manual 是普通触发，retry 是失败后重试
max_retries = 最多允许重试几次
retry_count = 当前是第几次重试
retry_of_job_id = 如果这是 retry job，它重试的是哪条旧 job
lock_ttl_seconds = 运行锁有效时间，防止异常退出后锁永远不释放
```

第 48-56 行：先写 job 记录

```python
job_id = f"JOB-{uuid4().hex[:12].upper()}"
self._save_job(
    job_id=job_id,
    trigger_type=trigger_type,
    status="started",
    max_retries=max_retries,
    retry_count=retry_count,
    retry_of_job_id=retry_of_job_id,
)
```

意思是：

```text
每次后台触发一开始就先落库。
哪怕后面失败，也能查到这次 job。

job_id = 这次后台任务编号
status = started，表示刚开始
```

第 57-68 行：抢运行锁

```python
owner = job_id
if not self._acquire_lock(owner=owner, ttl_seconds=lock_ttl_seconds):
    reason = "已有 worker 运行锁，跳过本次后台触发。"
    self._finish_job(job_id=job_id, status="skipped", skipped_reason=reason)
    return WorkerTriggerResult(triggered=False, skipped=True, reason=reason)
```

意思是：

```text
运行锁就是“现在是不是已经有 worker 在跑”。
如果锁还没过期，就说明本轮不要再跑。
于是把 job 状态改成 skipped。
```

这里的 `owner` 用 job_id。
意思是：这把锁属于当前这次 job。
释放锁时也会用 owner 校验，避免误删别人的锁。

第 70-90 行：看待处理中心，避免重复建议

```python
inbox = get_agent_inbox(self.db_path)
existing_waiting_run_ids = [run.run_id for run in inbox.waiting_runs]
if existing_waiting_run_ids and not force:
    reason = "已有等待审批的 AgentRun，跳过本次后台触发。"
    self._finish_job(job_id=job_id, status="skipped", skipped_reason=reason)
    return WorkerTriggerResult(
        triggered=False,
        skipped=True,
        reason=reason,
        existing_waiting_run_ids=existing_waiting_run_ids,
        job_id=job_id,
        lock_acquired=True,
    )
```

意思是：

```text
因为后台 Agent 如果每 5 分钟都发现同一个库存风险，
不应该每 5 分钟都生成一条重复审批。
它应该等你先处理当前待审批事项。
```

所以：

```text
有等待审批 Run + 没有 force = 跳过
没有等待审批 Run = 可以创建新的 AgentRun
```

第 92-109 行：真正触发 AgentShell

```python
shell_result = AgentShell(db_path=self.db_path, trace_path=self.trace_path).run(goal=goal)
run = shell_result.run
self._finish_job(job_id=job_id, status="completed", run_id=run.run_id)
return WorkerTriggerResult(
    triggered=True,
    run=run,
    job_id=job_id,
    lock_acquired=True,
)
```

意思是：

```text
AgentWorker 触发的是 AgentShell。
AgentShell 先判断目标，再调用 AgentRuntime 创建 AgentRun。
AgentWorker 不负责判断风险，也不负责执行工具。
```

第 110-118 行：失败记录和释放锁

```python
except Exception as exc:
    self._finish_job(job_id=job_id, status="failed", error_message=str(exc))
    raise
finally:
    self._release_lock(owner=owner)
```

意思是：

```text
如果运行过程中报错，job 会被标记为 failed。
finally 不管成功、跳过还是失败都会执行。
所以锁会被释放。
```

### `AgentWorker.retry_failed_job`

```python
def retry_failed_job(self, job_id: str, goal: str = DEFAULT_WORKER_GOAL, force: bool = True):
    failed_job = session.exec(
        select(WorkerJobRecord).where(WorkerJobRecord.job_id == job_id)
    ).first()
    if failed_job.status != "failed":
        raise ValueError(...)
    if failed_job.retry_count >= failed_job.max_retries:
        raise ValueError(...)
    return self.trigger_once(
        goal=goal,
        force=force,
        trigger_type="retry",
        retry_count=failed_job.retry_count + 1,
        max_retries=failed_job.max_retries,
        retry_of_job_id=job_id,
    )
```

意思是：

```text
先找到旧 job。
只有 failed 状态的 job 才能重试。
如果已经达到最大重试次数，就拒绝。
否则重新调用 trigger_once。
新 job 的 trigger_type 是 retry。
新 job 的 retry_of_job_id 指向旧 job_id。
```

一句话理解：

```text
retry_failed_job 不会复活旧 job。
它会创建一条新的 retry job，并保留“我是重试哪条失败 job”的关系。
```

一句话总结：

```text
AgentWorker = 后台触发器。
它让 Agent 可以自己产生待办，但不越过审批。
现在它还会记录每次后台触发、避免本地并发触发，并支持手动重试失败 job。
```

### `get_agent_inbox`

```python
waiting_runs = session.exec(
    select(AgentRunRecord)
    .where(AgentRunRecord.status == AgentRunStatus.WAITING_FOR_APPROVAL)
).all()
```

意思是：

```text
查出所有正在等待人工审批的 AgentRun。
```

然后：

```python
pending_tasks = session.exec(
    select(OpsTask).where(OpsTask.status == "pending")
).all()
```

意思是：

```text
查出所有还没完成或取消的本地运营任务。
```

最后返回：

```text
AgentInboxView(
  waiting_runs_count,
  waiting_actions_count,
  pending_tasks_count,
  waiting_runs,
  pending_tasks
)
```

一句话总结：

```text
Inbox = Agent 的待办中心。
它不做决策，也不执行工具，只回答“现在还有什么等人处理”。
```

---

## 16. 最佳阅读顺序

建议你不要按文件夹顺序读，而是按运行链路读。

第一遍只读主流程：

```text
1. 第 1 节：config.py
   先知道数据库、trace、memory、LLM 配置从哪里来。

2. 第 2 节：cli.py
   先知道命令从哪里进来。

3. 新增 shell.py
   看懂 AgentShell 和 GoalRouter，理解目标怎么先被路由。

4. 第 13 节：agent/runtime.py
   看懂 AgentRunStatus、start_run、get_run、get_events、approve_run。
   这是当前最像 Agent 运行时的文件。

5. 第 14 节：api.py
   看懂 API 怎么复用 AgentShell 和 AgentRuntime，token 怎么检查，审计字段怎么传，以及 serve 怎么启动本地服务。

6. 第 15 节：scheduler.py / worker.py / inbox.py
   看懂调度器、后台触发、job 记录、运行锁、失败重试和待处理中心。

7. 第 3 节：app.py
   看懂 tick、approve、explain 三条传统命令主线。

8. 第 4 节：schemas.py
   看懂 Alert、ActionProposal、InventoryExplanation。

9. 第 5 节：data_gateway.py
   看懂 context 是怎么来的。

10. 第 6 节：inventory_risk.py
   看懂 Alert 是怎么生成的。

11. 第 7 节：planner.py
   看懂 ActionProposal 是怎么生成的。

12. 第 8 节：intent_router.py
   看懂 ask 问题怎么被分到 explain、tick、report。

13. 第 9 节：llm/client.py / llm/prompts.py
   看懂 LLM 为什么只能润色文字，不能改变业务判断。

14. 第 10 节：policy.py
   看懂为什么必须 approve。

15. 第 11 节：explainer.py
   看懂 explain 为什么和 tick 不矛盾。

16. 第 12 节：registry.py / ops_tasks.py
   看懂 approve 或 run-approve 后到底哪里写数据库。

17. 回到第 3 节 app.py 的 list_tasks / complete_task / cancel_task
   看懂任务如何从 pending 变成 completed 或 cancelled。
```

第一遍先不要读：

```text
tests/ = 测试代码
evals/ = 评测代码
memory/ = 业务记忆
observability/ = 运行记录工具
data/models.py = 数据库表定义
```

等你能回答下面这些问题，再回头读这些文件：

```text
1. seed 为什么要先跑？
2. agent.local.yaml 为什么可以放 key，但不能提交？
3. run-goal 为什么会暂停在 waiting_for_approval？
4. AgentRunRecord 和 AgentRunStepRecord 分别保存什么？
5. AgentRunStatus 为什么要限制状态变化？
6. status_history 为什么能看到一次 Run 经历过哪些状态？
7. run-status 为什么能看到每一步？
8. events 为什么能像日志一样显示运行过程？
9. run-approve 为什么能恢复同一次 Run？
10. trigger 为什么能触发检查，但不会直接创建任务？
11. inbox 为什么能集中看到等待审批 Run 和 pending 任务？
12. AgentWorker 为什么默认跳过已有等待审批 Run？
13. serve 为什么只是启动 API，不代表 Agent 自动执行？
14. tick 为什么不会创建任务？
15. Alert 是谁生成的？
16. ActionProposal 是谁生成的？
17. GuardrailPolicy 为什么要存在？
18. approve 为什么要重新跑 tick？
19. explain 为什么不会写 OpsTask？
20. ToolRegistry 为什么能防止乱执行工具？
21. create_restock_task 在哪里真正写数据库？
22. ask 为什么不是自由聊天，而是先经过 IntentRouter？
23. reject 为什么不执行工具，但仍然要写 AgentDecision？
24. LLM 为什么只能改写 explanation/report 文本，不能改库存风险判断？
25. tasks 为什么只是查看任务，不执行采购？
26. complete/cancel 为什么只更新本地任务状态，不自动修改真实库存？
27. tick 为什么会跳过已有 pending 补货任务对应的重复 action？
```

如果你能把这些问题说清楚，就说明当前版本的 Agent 主链路已经读懂了。
