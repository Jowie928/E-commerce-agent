# 电商运营 Agent 架构说明

## 1. 这个 Agent 解决什么问题

第一版解决一个具体运营问题：库存运营人员需要每天识别哪些 SKU 快断货、为什么危险、下一步应该创建什么任务。Agent 不直接采购，也不越过用户执行高风险动作，而是生成可审计的告警和补货建议。

## 2. 为什么第一版不用 LangGraph / Rivet

当前流程短、边界清楚、风险点明确。直接引入大型 agent 编排框架会增加调试成本和隐式状态，不利于解释每一步为什么发生。第一版先用普通 Python workflow 保持透明，等订单、退款、自然语言路由和长期记忆复杂起来后，再评估是否需要 LangGraph、Rivet 或 MCP 包装。

## 3. workflow-first 是什么意思

workflow-first 指业务流程由代码控制，而不是让模型自由决定下一步。`run_tick` 的顺序固定为读取数据、检测风险、生成计划、检查 guardrail、写 trace。LLM 后续只适合做解释、摘要和建议文本，不负责绕过审批直接调用写工具。

## 4. Harness 有哪些组件

- CLI: `ecommerce_ops_agent/cli.py`，提供 seed、tick、approve、eval、trace-summary 等命令。
- App workflow: `ecommerce_ops_agent/app.py`，串联主动扫描和审批流程。
- Data layer: `ecommerce_ops_agent/data/`，定义 SQLite 模型、初始化和 demo seed。
- Memory: `memory/` 和 `ecommerce_ops_agent/memory/`，保存可编辑的业务背景。
- Observability: `ecommerce_ops_agent/observability/`，写入 JSONL trace 并汇总指标。

## 5. 核心组件职责

- DataGateway: 只读业务上下文入口，屏蔽 SQL 查询细节。
- Detector: 当前是 `InventoryRiskDetector`，把库存上下文转成 `Alert`。
- Planner: 当前是 `RuleBasedPlanner`，把 `Alert` 转成 `ActionProposal`。
- Explainer: 当前是 `InventoryExplainer`，把 SKU 库存、销量、断货时间、补货周期和 action proposal 组织成可读解释。
- Guardrail: 检查 action 是否在白名单中，以及是否必须人工审批。
- ToolRegistry: 只执行注册过的工具，当前工具是创建补货 OpsTask。
- TraceLogger: 记录 tick、guardrail、approval 等事件，方便复盘。
- EvalRunner: 用固定 demo 场景验证 Agent 能发现风险并生成动作。

## 6. 第一版 sandbox 怎么做

第一版的 sandbox 是轻量控制：写操作必须经过 `ToolRegistry`，工具类型必须在 `GuardrailPolicy` 白名单中，高风险补货动作必须人工 approve。`tick` 和 `explain` 只生成告警、建议和解释，不写任务；只有 `approve ACTION_ID` 才会执行工具并写入数据库。

## 7. 后续扩展方向

- MCP: 把现有工具包装成 MCP server，但仍保留白名单和审批。
- Reflection: 读取 trace 和 eval 结果，生成候选 memory，先进入 `pending_memory.md`。
- 订单: 增加履约异常 detector 和订单上下文 gateway。
- 退款: 增加退款/退货风险 detector，但默认只建议、不执行。
- LLM: 用于解释 evidence、整理运营建议和自然语言 ask 路由。
