# 电商运营 Agent 工作流

下文中的 `agent` 是命令别名；当前项目可直接使用 `python -m ecommerce_ops_agent.cli`。

## agent seed

用户看到什么：CLI 输出 demo 数据已写入数据库路径。

系统内部做什么：`ecommerce_ops_agent/data/seed.py` 调用 `init_db` 创建 SQLite 表，并写入组织、店铺、SKU、库存快照、供应商、运输规则和补货策略。

涉及代码文件：`ecommerce_ops_agent/cli.py`、`ecommerce_ops_agent/data/database.py`、`ecommerce_ops_agent/data/models.py`、`ecommerce_ops_agent/data/seed.py`。

为什么这样设计：先用可复现假数据验证业务闭环，避免接入真实数据库带来安全和隐私风险。

## agent tick

用户看到什么：CLI 输出库存风险表格，并显示生成了多少个 action proposal。

系统内部做什么：`run_tick` 读取库存上下文，检测断货风险，规划补货 action，经过 guardrail 后返回待审批 actions，并写入 JSONL trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/gateway/data_gateway.py`、`ecommerce_ops_agent/detectors/inventory_risk.py`、`ecommerce_ops_agent/agent/planner.py`、`ecommerce_ops_agent/guardrails/policy.py`、`ecommerce_ops_agent/observability/trace.py`。

为什么这样设计：主动扫描让 Agent 像运营助理一样发现问题，但 tick 阶段不写业务任务，降低误操作风险。

## agent approve

用户看到什么：CLI 输出已创建补货任务，包含任务 ID。

系统内部做什么：系统重新运行 tick 找到指定 action，通过 `ToolRegistry` 执行 `create_restock_task`，向 `OpsTask` 表写入 pending 任务，并记录 approval trace。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/tools/registry.py`、`ecommerce_ops_agent/tools/ops_tasks.py`、`ecommerce_ops_agent/data/models.py`。

为什么这样设计：把建议和执行拆开，确保写操作有明确的人工确认点和可审计记录。

## agent explain

用户看到什么：CLI 输出指定 SKU 的库存证据、预计断货时间、补货周期、供应缺口和建议 action。

系统内部做什么：系统读取同一份库存上下文，复用 detector、planner 和 guardrail 的结果，生成 `InventoryExplanation`。它只解释，不执行工具。

涉及代码文件：`ecommerce_ops_agent/app.py`、`ecommerce_ops_agent/agent/explainer.py`、`ecommerce_ops_agent/agent/schemas.py`、`ecommerce_ops_agent/cli.py`。

为什么这样设计：解释必须绑定真实 evidence，不能只输出笼统话术；同时保持 LLM 未接入时也能稳定运行。

## agent eval

用户看到什么：CLI 输出类似 `Eval: 1/1 passed, 0 failed`。

系统内部做什么：`run_evals` 为默认 case 创建临时数据库，seed demo 数据，运行 tick 和 explain，并检查是否命中 SKU-A high 风险、补货 action 和结构化解释证据。

涉及代码文件：`ecommerce_ops_agent/evals/cases.py`、`ecommerce_ops_agent/evals/runner.py`、`ecommerce_ops_agent/app.py`。

为什么这样设计：eval 证明 Agent 不是只会输出文本，而是在固定场景下稳定地产生正确业务结果。

## agent trace-summary

用户看到什么：CLI 输出 trace 中各事件计数，以及最近一次 tick 的 alerts/actions 数量。

系统内部做什么：`summarize_trace` 读取 JSONL trace，统计 event_type 出现次数，并提取最新 `tick_finished` payload。

涉及代码文件：`ecommerce_ops_agent/observability/metrics.py`、`ecommerce_ops_agent/observability/trace.py`、`ecommerce_ops_agent/cli.py`。

为什么这样设计：trace summary 是最小监控面板，帮助运营和开发快速确认 Agent 做了什么、产生了多少风险和建议。
