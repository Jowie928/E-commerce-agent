# E-commerce Ops Agent

一个透明、可控、可评测的电商运营 CLI Agent demo。第一版聚焦库存和补货风险：生成 demo 数据，主动扫描库存风险，给出补货 action proposal，经过人工 approve 后才写入任务记录。

## 项目定位

这个项目不是聊天机器人，也不是完整 ERP。它是一个 workflow-first 的运营助理样例：业务流程由代码明确编排，LLM 后续只用于解释和建议，所有写操作都通过工具白名单、审批 gate 和 trace 记录控制。

## 快速开始

```powershell
python -m pip install typer rich sqlmodel pydantic pyyaml pytest
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli tick
python -m ecommerce_ops_agent.cli explain SKU-A
python -m ecommerce_ops_agent.cli approve ACT-RESTOCK-SKU-A
python -m ecommerce_ops_agent.cli eval
python -m ecommerce_ops_agent.cli trace-summary
```

## 命令列表

- `seed`: 初始化 SQLite demo 数据。
- `tick`: 扫描库存风险，输出 alerts，并生成待审批 action proposals。
- `explain SKU`: 解释指定 SKU 的库存风险证据和建议动作。
- `approve ACTION_ID`: 执行指定 action，目前会创建补货任务。
- `reject ACTION_ID`: 拒绝指定 action，目前只记录用户选择的 CLI 行为。
- `eval`: 运行固定端到端评测场景。
- `trace-summary`: 汇总最近 trace 的事件和 tick 结果。
- `version`: 输出版本信息。

## 第一版能力

- 使用 SQLite 和 SQLModel 保存通用电商 demo 数据。
- 通过 DataGateway 读取库存、供应商、补货策略和运输规则上下文。
- 使用 InventoryRiskDetector 发现 SKU 断货风险。
- 使用 RuleBasedPlanner 生成补货 action proposal。
- 使用 InventoryExplainer 输出 SKU 风险的结构化证据说明。
- 使用 GuardrailPolicy 强制高风险动作人工确认。
- 使用 ToolRegistry 执行白名单工具，当前只允许创建补货任务。
- 使用 JSONL trace 和 eval runner 保留可审计、可评测记录。

## 不做什么

- 不连接真实公司数据库。
- 不复制真实客户、订单、供应商或内部敏感字段。
- 不执行真实采购、退款、取消订单等高风险动作。
- 不使用 LangGraph、Rivet、CrewAI、AutoGen 等大型编排框架。
- 不接 LLM API；当前解释由规则和 evidence 确定性生成。
- 不做前端、完整 dashboard、MCP server 或向量数据库。

## 参考资料

- Anthropic Engineering: Building Effective Agents
- 本地 akashic-agent 参考：`D:\agent-reference`
- 公司 ORM 模型只作为结构参考：`D:\Revenuealot_Backend\app\models`
- 旧项目 PR Review Agent：`D:\mul-agent-PR`

更多设计说明见 [中文架构文档](docs/architecture-cn.md) 和 [工作流文档](docs/workflow-cn.md)。
