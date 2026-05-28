# E-commerce Ops Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个透明、可控、可评测的电商运营 CLI Agent，第一版聚焦库存/补货风险，后续可扩展到订单、退款、供应商和经营指标。

**Architecture:** 第一版采用 workflow-first，而不是 full autonomous agent。业务流程由代码控制，LLM 只用于解释、总结和生成建议；所有写操作都经过 tool whitelist、dry-run、approval gate 和 audit log。项目先手写轻量 Agent Harness，避免 LangGraph、Rivet、CrewAI、AutoGen 等黑盒编排框架，等流程复杂后再评估引入。

**Tech Stack:** Python, Typer, Rich, SQLModel, SQLite, Pydantic, pytest, YAML/Markdown memory, JSONL trace.

---

## 0. 这份计划在做什么

这份计划不是要一次做完一个完整电商 ERP，也不是做一个聊天机器人。

第一版只做一条清晰主线：

```text
生成假数据
  -> 主动扫描库存/补货风险
  -> 解释为什么有风险
  -> 生成补货/调拨任务建议
  -> 用户确认
  -> 写入任务记录
  -> 留下 trace 和 eval 结果
```

大白话说：这个 Agent 先像一个“库存运营助理”。它每天帮你看哪些 SKU 快断货、为什么危险、建议做什么，但不会绕过你直接采购或退款。

## 1. 参考资料和边界

### 已参考内容

- Anthropic Engineering: `https://www.anthropic.com/engineering/building-effective-agents`
- akashic-agent 本地参考：`D:\agent-reference`
- 公司 ORM 模型路径：`D:\Revenuealot_Backend\app\models`
- 旧项目 PR Review Agent：`D:\mul-agent-PR`

### 从 Anthropic 文章吸收的原则

- 先用简单、透明、可组合的 workflow。
- 不要一开始就上复杂 agent 框架。
- 认真设计工具接口，让模型容易正确调用。
- 高风险系统必须有 guardrail、sandbox、trace 和 eval。

### 从 akashic-agent 吸收的原则

- proactive loop：Agent 可以主动 tick，不只等用户提问。
- DataGateway：先取真实业务上下文，再判断。
- memory 分层：长期记忆、候选记忆、最近上下文分开。
- source_ref：每个判断都能追到证据来源。
- controlled action：Agent 先提议，执行要受控。
- observe/trace：运行过程可回看。

### 从公司 ORM 吸收的业务结构

只抽象结构，不复制内部命名和敏感字段。

第一版会抽象这些通用模型：

```text
Organization
Store
Product
Listing
InventoryNode
InventorySnapshot
ReorderPolicy
TransitRule
Supplier
SupplierProduct
OpsTask
AgentDecision
```

订单、退款、退货模型暂时作为 roadmap，不进入第一版主流程。

## 2. 第一版不做什么

第一版明确不做这些，避免项目失控：

- 不接真实公司数据库。
- 不复制公司内部表名、字段名、真实客户、真实订单、真实供应商。
- 不做前端。
- 不做真实采购、真实退款、真实取消订单。
- 不使用 LangGraph / Rivet / CrewAI / AutoGen。
- 不做完整 MCP server。
- 不做向量数据库。
- 不做完整 dashboard。

第一版只做 CLI + SQLite 假数据 + 可控业务闭环。

## 3. 目标目录结构

```text
ecommerce_ops_agent/
  __init__.py
  cli.py
  app.py
  config.py

  data/
    __init__.py
    database.py
    models.py
    seed.py

  gateway/
    __init__.py
    data_gateway.py

  detectors/
    __init__.py
    inventory_risk.py

  memory/
    __init__.py
    store.py
    defaults/
      store_profile.md
      policies.yaml
      suppliers.yaml
      sku_notes.yaml

  agent/
    __init__.py
    schemas.py
    planner.py
    intent_router.py

  tools/
    __init__.py
    registry.py
    ops_tasks.py

  guardrails/
    __init__.py
    policy.py

  observability/
    __init__.py
    trace.py
    metrics.py

  evals/
    __init__.py
    runner.py
    cases.py

tests/
  test_seed.py
  test_gateway.py
  test_inventory_detector.py
  test_guardrails.py
  test_tool_registry.py
  test_eval_runner.py

docs/
  architecture-cn.md
  workflow-cn.md
  superpowers/
    plans/
      2026-05-25-ecommerce-ops-agent.md

memory/
  store_profile.md
  policies.yaml
  suppliers.yaml
  sku_notes.yaml
  pending_memory.md
  decision_history.jsonl

.traces/
  .gitkeep
```

## 4. 核心对象说明

### Alert

Alert 是 Agent 发现的问题。

例子：

```text
SKU-A 预计 3 天后断货，但补货最快 9 天到，所以是高风险。
```

### ActionProposal

ActionProposal 是 Agent 建议做的动作。

例子：

```text
建议创建补货任务：SKU-A 补货 120 件，需要人工确认。
```

### OpsTask

OpsTask 是用户确认后真正写入数据库的任务。

例子：

```text
任务类型：补货
SKU：SKU-A
数量：120
状态：pending
来源：agent
```

### TraceEvent

TraceEvent 是运行记录。

例子：

```text
Agent 读取了 20 个 SKU，发现 3 个库存风险，生成 2 个 action，其中 1 个需要审批。
```

## 5. 命令设计

第一版 CLI 命令：

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli tick
python -m ecommerce_ops_agent.cli alerts
python -m ecommerce_ops_agent.cli approve ACT-001
python -m ecommerce_ops_agent.cli reject ACT-001
python -m ecommerce_ops_agent.cli eval
python -m ecommerce_ops_agent.cli trace-summary
```

后续可以通过包装脚本简化成：

```powershell
agent tick
```

## 6. 实施任务

### Task 1: 初始化 Python 项目骨架

**Files:**
- Create: `pyproject.toml`
- Create: `README.md`
- Create: `ecommerce_ops_agent/__init__.py`
- Create: `ecommerce_ops_agent/cli.py`
- Create: `tests/test_cli.py`

- [ ] **Step 1: 创建最小 CLI 测试**

```python
from typer.testing import CliRunner

from ecommerce_ops_agent.cli import app


def test_cli_version_command():
    runner = CliRunner()
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "E-commerce Ops Agent" in result.stdout
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_cli.py -v
```

Expected:

```text
FAIL，因为 ecommerce_ops_agent.cli 还不存在
```

- [ ] **Step 3: 创建最小 CLI 实现**

```python
import typer

app = typer.Typer(help="E-commerce Ops Agent CLI")


@app.command()
def version() -> None:
    typer.echo("E-commerce Ops Agent v0.1.0")


if __name__ == "__main__":
    app()
```

- [ ] **Step 4: 创建 `pyproject.toml`**

```toml
[project]
name = "ecommerce-ops-agent"
version = "0.1.0"
description = "A transparent CLI agent for e-commerce operations."
requires-python = ">=3.11"
dependencies = [
  "typer>=0.12",
  "rich>=13.0",
  "sqlmodel>=0.0.22",
  "pydantic>=2.0",
  "pyyaml>=6.0",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.0",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_cli.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add pyproject.toml README.md ecommerce_ops_agent tests
git commit -m "chore: initialize ecommerce ops agent cli"
```

### Task 2: 建立 SQLite 数据模型

**Files:**
- Create: `ecommerce_ops_agent/data/__init__.py`
- Create: `ecommerce_ops_agent/data/models.py`
- Create: `ecommerce_ops_agent/data/database.py`
- Create: `tests/test_models.py`

- [ ] **Step 1: 写模型测试**

```python
from ecommerce_ops_agent.data.models import Product, InventorySnapshot


def test_product_has_generic_sku_fields():
    product = Product(sku="SKU-A", name="Demo Product", daily_sales=10)
    assert product.sku == "SKU-A"
    assert product.daily_sales == 10


def test_inventory_snapshot_tracks_on_hand_and_in_transit():
    snapshot = InventorySnapshot(
        sku="SKU-A",
        node_id="NODE-PLATFORM",
        on_hand=20,
        in_transit=30,
    )
    assert snapshot.on_hand == 20
    assert snapshot.in_transit == 30
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_models.py -v
```

Expected:

```text
FAIL，因为数据模型还不存在
```

- [ ] **Step 3: 实现模型**

```python
from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class Organization(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str


class Store(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: int = Field(index=True)
    platform: str = Field(index=True)
    name: str


class Product(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: int = Field(default=1, index=True)
    sku: str = Field(index=True, unique=True)
    name: str
    daily_sales: float = 0
    is_priority: bool = False
    gross_margin: float = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)


class InventoryNode(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    node_id: str = Field(index=True, unique=True)
    name: str
    node_type: str
    platform: str = "internal"


class InventorySnapshot(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    sku: str = Field(index=True)
    node_id: str = Field(index=True)
    on_hand: int = 0
    in_transit: int = 0
    reserved: int = 0
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class ReorderPolicy(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    organization_id: int = Field(default=1, index=True)
    safety_stock_days: int = 7
    reorder_cycle_days: int = 30
    prep_days: int = 2
    high_risk_days: int = 5
    medium_risk_days: int = 10


class TransitRule(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    from_node_id: str = Field(index=True)
    to_node_id: str = Field(index=True)
    transit_type: str
    standard_days: int


class Supplier(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    supplier_code: str = Field(index=True, unique=True)
    name: str
    default_lead_time_days: int = 7
    reliability_score: float = 0.8


class SupplierProduct(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    supplier_code: str = Field(index=True)
    sku: str = Field(index=True)
    supplier_stock: int = 0
    cost_price: float = 0
    min_order_quantity: int = 1
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class OpsTask(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    task_id: str = Field(index=True, unique=True)
    task_type: str
    sku: str = Field(index=True)
    status: str = "pending"
    payload_json: str
    source_ref: str
    created_at: datetime = Field(default_factory=datetime.utcnow)


class AgentDecision(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    run_id: str = Field(index=True)
    decision_type: str
    target_ref: str = Field(index=True)
    outcome: str
    reason: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
```

- [ ] **Step 4: 实现数据库初始化**

```python
from pathlib import Path

from sqlmodel import SQLModel, Session, create_engine


DEFAULT_DB_PATH = Path("data/ecommerce_agent.db")


def create_db_engine(db_path: Path = DEFAULT_DB_PATH):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{db_path}", echo=False)


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    engine = create_db_engine(db_path)
    SQLModel.metadata.create_all(engine)


def get_session(db_path: Path = DEFAULT_DB_PATH) -> Session:
    engine = create_db_engine(db_path)
    return Session(engine)
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_models.py -v
```

Expected:

```text
2 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/data tests/test_models.py
git commit -m "feat: add ecommerce demo data models"
```

### Task 3: 生成假数据

**Files:**
- Create: `ecommerce_ops_agent/data/seed.py`
- Modify: `ecommerce_ops_agent/cli.py`
- Create: `tests/test_seed.py`

- [ ] **Step 1: 写 seed 测试**

```python
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import Product, SupplierProduct
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_seed_demo_data_creates_products_and_supplier_stock(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    seed_demo_data(db_path)

    with get_session(db_path) as session:
        products = session.exec(select(Product)).all()
        supplier_products = session.exec(select(SupplierProduct)).all()

    assert len(products) >= 3
    assert any(product.sku == "SKU-A" for product in products)
    assert any(item.sku == "SKU-A" for item in supplier_products)
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_seed.py -v
```

Expected:

```text
FAIL，因为 seed_demo_data 还不存在
```

- [ ] **Step 3: 实现 seed 数据**

```python
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import (
    InventoryNode,
    InventorySnapshot,
    Organization,
    Product,
    ReorderPolicy,
    Store,
    Supplier,
    SupplierProduct,
    TransitRule,
)


def seed_demo_data(db_path: Path) -> None:
    init_db(db_path)
    with get_session(db_path) as session:
        if session.exec(select(Product)).first():
            return

        session.add(Organization(id=1, name="Demo Commerce Co"))
        session.add(Store(id=1, organization_id=1, platform="marketplace", name="Demo Marketplace Store"))

        session.add(Product(sku="SKU-A", name="Priority Coffee Grinder", daily_sales=10, is_priority=True, gross_margin=0.42))
        session.add(Product(sku="SKU-B", name="Standard Water Bottle", daily_sales=2, is_priority=False, gross_margin=0.18))
        session.add(Product(sku="SKU-C", name="New Kitchen Scale", daily_sales=5, is_priority=True, gross_margin=0.35))

        session.add(InventoryNode(node_id="NODE-INTERNAL", name="Internal Warehouse", node_type="inner", platform="internal"))
        session.add(InventoryNode(node_id="NODE-PLATFORM", name="Platform Warehouse", node_type="outer", platform="marketplace"))

        session.add(InventorySnapshot(sku="SKU-A", node_id="NODE-PLATFORM", on_hand=20, in_transit=0))
        session.add(InventorySnapshot(sku="SKU-B", node_id="NODE-PLATFORM", on_hand=120, in_transit=0))
        session.add(InventorySnapshot(sku="SKU-C", node_id="NODE-PLATFORM", on_hand=18, in_transit=20))

        session.add(ReorderPolicy(organization_id=1, safety_stock_days=7, reorder_cycle_days=30, prep_days=2))
        session.add(TransitRule(from_node_id="NODE-INTERNAL", to_node_id="NODE-PLATFORM", transit_type="standard", standard_days=7))

        session.add(Supplier(supplier_code="SUP-1", name="Demo Supplier One", default_lead_time_days=7, reliability_score=0.75))
        session.add(SupplierProduct(supplier_code="SUP-1", sku="SKU-A", supplier_stock=200, cost_price=25, min_order_quantity=50))
        session.add(SupplierProduct(supplier_code="SUP-1", sku="SKU-B", supplier_stock=1000, cost_price=5, min_order_quantity=100))
        session.add(SupplierProduct(supplier_code="SUP-1", sku="SKU-C", supplier_stock=40, cost_price=12, min_order_quantity=50))

        session.commit()
```

- [ ] **Step 4: 给 CLI 加 seed 命令**

```python
from pathlib import Path

import typer

from ecommerce_ops_agent.data.seed import seed_demo_data

app = typer.Typer(help="E-commerce Ops Agent CLI")


@app.command()
def version() -> None:
    typer.echo("E-commerce Ops Agent v0.1.0")


@app.command()
def seed(db_path: Path = Path("data/ecommerce_agent.db")) -> None:
    seed_demo_data(db_path)
    typer.echo(f"Seeded demo data into {db_path}")


if __name__ == "__main__":
    app()
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_seed.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/data/seed.py ecommerce_ops_agent/cli.py tests/test_seed.py
git commit -m "feat: seed ecommerce demo data"
```

### Task 4: 实现 DataGateway

**Files:**
- Create: `ecommerce_ops_agent/gateway/__init__.py`
- Create: `ecommerce_ops_agent/gateway/data_gateway.py`
- Create: `tests/test_gateway.py`

- [ ] **Step 1: 写 Gateway 测试**

```python
from pathlib import Path

from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.gateway.data_gateway import DataGateway


def test_gateway_loads_inventory_context(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    seed_demo_data(db_path)

    gateway = DataGateway(db_path)
    context = gateway.load_inventory_context()

    assert len(context.products) >= 3
    assert len(context.inventory_snapshots) >= 3
    assert context.reorder_policy.safety_stock_days == 7
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_gateway.py -v
```

Expected:

```text
FAIL，因为 DataGateway 还不存在
```

- [ ] **Step 3: 实现 Gateway**

```python
from dataclasses import dataclass
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import (
    InventorySnapshot,
    Product,
    ReorderPolicy,
    Supplier,
    SupplierProduct,
    TransitRule,
)


@dataclass(frozen=True)
class InventoryContext:
    products: list[Product]
    inventory_snapshots: list[InventorySnapshot]
    reorder_policy: ReorderPolicy
    suppliers: list[Supplier]
    supplier_products: list[SupplierProduct]
    transit_rules: list[TransitRule]


class DataGateway:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def load_inventory_context(self) -> InventoryContext:
        with get_session(self.db_path) as session:
            products = session.exec(select(Product)).all()
            snapshots = session.exec(select(InventorySnapshot)).all()
            policy = session.exec(select(ReorderPolicy)).first()
            suppliers = session.exec(select(Supplier)).all()
            supplier_products = session.exec(select(SupplierProduct)).all()
            transit_rules = session.exec(select(TransitRule)).all()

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

- [ ] **Step 4: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_gateway.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 5: 提交**

```powershell
git add ecommerce_ops_agent/gateway tests/test_gateway.py
git commit -m "feat: add data gateway for inventory context"
```

### Task 5: 实现库存风险 Detector

**Files:**
- Create: `ecommerce_ops_agent/agent/__init__.py`
- Create: `ecommerce_ops_agent/agent/schemas.py`
- Create: `ecommerce_ops_agent/detectors/__init__.py`
- Create: `ecommerce_ops_agent/detectors/inventory_risk.py`
- Create: `tests/test_inventory_detector.py`

- [ ] **Step 1: 写 Detector 测试**

```python
from pathlib import Path

from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway


def test_inventory_detector_flags_priority_stockout_risk(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    seed_demo_data(db_path)

    context = DataGateway(db_path).load_inventory_context()
    alerts = InventoryRiskDetector().detect(context)

    sku_a_alerts = [alert for alert in alerts if alert.target_ref == "SKU-A"]
    assert sku_a_alerts
    assert sku_a_alerts[0].severity == "high"
    assert "预计" in sku_a_alerts[0].reason
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_inventory_detector.py -v
```

Expected:

```text
FAIL，因为 InventoryRiskDetector 还不存在
```

- [ ] **Step 3: 定义 Alert schema**

```python
from pydantic import BaseModel, Field


class EvidenceRef(BaseModel):
    source_ref: str
    summary: str


class Alert(BaseModel):
    alert_id: str
    alert_type: str
    severity: str
    target_ref: str
    title: str
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list)
```

- [ ] **Step 4: 实现库存风险检测**

```python
from ecommerce_ops_agent.agent.schemas import Alert, EvidenceRef
from ecommerce_ops_agent.gateway.data_gateway import InventoryContext


class InventoryRiskDetector:
    def detect(self, context: InventoryContext) -> list[Alert]:
        snapshots_by_sku = {item.sku: item for item in context.inventory_snapshots}
        alerts: list[Alert] = []

        for product in context.products:
            snapshot = snapshots_by_sku.get(product.sku)
            if snapshot is None or product.daily_sales <= 0:
                continue

            available = snapshot.on_hand + snapshot.in_transit
            days_until_stockout = available / product.daily_sales
            lead_time_days = self._estimate_lead_time(context)
            risk_gap = lead_time_days - days_until_stockout

            if days_until_stockout <= context.reorder_policy.high_risk_days or risk_gap > 0:
                severity = "high" if product.is_priority or risk_gap >= 3 else "medium"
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

        return alerts

    def _estimate_lead_time(self, context: InventoryContext) -> int:
        transit_days = max((rule.standard_days for rule in context.transit_rules), default=0)
        supplier_days = max((supplier.default_lead_time_days for supplier in context.suppliers), default=0)
        return supplier_days + transit_days + context.reorder_policy.prep_days
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_inventory_detector.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/agent ecommerce_ops_agent/detectors tests/test_inventory_detector.py
git commit -m "feat: detect inventory stockout risks"
```

### Task 6: 实现 Planner 和 ActionProposal

**Files:**
- Modify: `ecommerce_ops_agent/agent/schemas.py`
- Create: `ecommerce_ops_agent/agent/planner.py`
- Create: `tests/test_planner.py`

- [ ] **Step 1: 写 Planner 测试**

```python
from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import Alert, EvidenceRef


def test_planner_generates_restock_action_for_stockout_alert():
    alert = Alert(
        alert_id="ALERT-STOCK-SKU-A",
        alert_type="inventory_stockout_risk",
        severity="high",
        target_ref="SKU-A",
        title="SKU-A 存在断货风险",
        reason="预计 2 天后断货，补货预计需要 9 天。",
        evidence=[EvidenceRef(source_ref="inventory:SKU-A", summary="库存不足")],
    )

    actions = RuleBasedPlanner().plan([alert])

    assert len(actions) == 1
    assert actions[0].action_type == "create_restock_task"
    assert actions[0].requires_approval is True
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_planner.py -v
```

Expected:

```text
FAIL，因为 RuleBasedPlanner 还不存在
```

- [ ] **Step 3: 增加 ActionProposal schema**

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

- [ ] **Step 4: 实现 RuleBasedPlanner**

```python
from ecommerce_ops_agent.agent.schemas import ActionProposal, Alert


class RuleBasedPlanner:
    def plan(self, alerts: list[Alert]) -> list[ActionProposal]:
        actions: list[ActionProposal] = []
        for alert in alerts:
            if alert.alert_type != "inventory_stockout_risk":
                continue
            suggested_quantity = 120 if alert.severity == "high" else 60
            actions.append(
                ActionProposal(
                    action_id=f"ACT-RESTOCK-{alert.target_ref}",
                    action_type="create_restock_task",
                    risk_level=alert.severity,
                    target_ref=alert.target_ref,
                    params={
                        "sku": alert.target_ref,
                        "suggested_quantity": suggested_quantity,
                    },
                    reason=f"根据告警 {alert.alert_id}，建议创建补货任务。",
                    evidence=alert.evidence,
                    requires_approval=True,
                )
            )
        return actions
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_planner.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/agent tests/test_planner.py
git commit -m "feat: plan restock actions from inventory alerts"
```

### Task 7: 实现 Guardrail 和轻量 Sandbox

**Files:**
- Create: `ecommerce_ops_agent/guardrails/__init__.py`
- Create: `ecommerce_ops_agent/guardrails/policy.py`
- Create: `tests/test_guardrails.py`

- [ ] **Step 1: 写 Guardrail 测试**

```python
from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy


def test_high_risk_restock_requires_approval():
    action = ActionProposal(
        action_id="ACT-RESTOCK-SKU-A",
        action_type="create_restock_task",
        risk_level="high",
        target_ref="SKU-A",
        params={"sku": "SKU-A", "suggested_quantity": 120},
        reason="补货风险高",
        requires_approval=False,
    )

    decision = GuardrailPolicy().check(action)

    assert decision.allowed is True
    assert decision.requires_approval is True


def test_unregistered_action_is_blocked():
    action = ActionProposal(
        action_id="ACT-REFUND-1",
        action_type="issue_refund",
        risk_level="high",
        target_ref="ORDER-1",
        params={},
        reason="退款",
    )

    decision = GuardrailPolicy().check(action)

    assert decision.allowed is False
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_guardrails.py -v
```

Expected:

```text
FAIL，因为 GuardrailPolicy 还不存在
```

- [ ] **Step 3: 实现 GuardrailPolicy**

```python
from pydantic import BaseModel

from ecommerce_ops_agent.agent.schemas import ActionProposal


class GuardrailDecision(BaseModel):
    allowed: bool
    requires_approval: bool
    reason: str


class GuardrailPolicy:
    allowed_actions = {"create_restock_task"}
    always_approval_actions = {"create_restock_task"}

    def check(self, action: ActionProposal) -> GuardrailDecision:
        if action.action_type not in self.allowed_actions:
            return GuardrailDecision(
                allowed=False,
                requires_approval=True,
                reason=f"动作 {action.action_type} 不在工具白名单中。",
            )

        requires_approval = (
            action.action_type in self.always_approval_actions
            or action.risk_level in {"medium", "high"}
            or action.requires_approval
        )

        return GuardrailDecision(
            allowed=True,
            requires_approval=requires_approval,
            reason="动作在白名单中，执行前需要人工确认。" if requires_approval else "动作允许自动执行。",
        )
```

- [ ] **Step 4: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_guardrails.py -v
```

Expected:

```text
2 passed
```

- [ ] **Step 5: 提交**

```powershell
git add ecommerce_ops_agent/guardrails tests/test_guardrails.py
git commit -m "feat: add guardrail policy for action approvals"
```

### Task 8: 实现 ToolRegistry 和 OpsTask 执行工具

**Files:**
- Create: `ecommerce_ops_agent/tools/__init__.py`
- Create: `ecommerce_ops_agent/tools/registry.py`
- Create: `ecommerce_ops_agent/tools/ops_tasks.py`
- Create: `tests/test_tool_registry.py`

- [ ] **Step 1: 写工具测试**

```python
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import OpsTask
from ecommerce_ops_agent.tools.registry import ToolRegistry


def test_tool_registry_creates_restock_task(tmp_path: Path):
    db_path = tmp_path / "test.db"
    init_db(db_path)

    registry = ToolRegistry(db_path)
    action = ActionProposal(
        action_id="ACT-RESTOCK-SKU-A",
        action_type="create_restock_task",
        risk_level="high",
        target_ref="SKU-A",
        params={"sku": "SKU-A", "suggested_quantity": 120},
        reason="库存风险",
        requires_approval=True,
    )

    result = registry.execute(action)

    assert result.success is True
    with get_session(db_path) as session:
        tasks = session.exec(select(OpsTask)).all()
    assert len(tasks) == 1
    assert tasks[0].sku == "SKU-A"
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_tool_registry.py -v
```

Expected:

```text
FAIL，因为 ToolRegistry 还不存在
```

- [ ] **Step 3: 实现工具执行结果和 registry**

```python
from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.tools.ops_tasks import create_restock_task


class ToolResult(BaseModel):
    success: bool
    message: str
    output: dict = {}


class ToolRegistry:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._tools = {
            "create_restock_task": create_restock_task,
        }

    def execute(self, action: ActionProposal) -> ToolResult:
        tool = self._tools.get(action.action_type)
        if tool is None:
            return ToolResult(success=False, message=f"工具 {action.action_type} 未注册")
        return tool(self.db_path, action)
```

- [ ] **Step 4: 实现 create_restock_task**

```python
import json
from pathlib import Path

from ecommerce_ops_agent.agent.schemas import ActionProposal
from ecommerce_ops_agent.data.database import get_session
from ecommerce_ops_agent.data.models import OpsTask


def create_restock_task(db_path: Path, action: ActionProposal):
    from ecommerce_ops_agent.tools.registry import ToolResult

    task = OpsTask(
        task_id=f"TASK-{action.action_id}",
        task_type="restock",
        sku=str(action.params["sku"]),
        status="pending",
        payload_json=json.dumps(action.params, ensure_ascii=False),
        source_ref=",".join(item.source_ref for item in action.evidence),
    )
    with get_session(db_path) as session:
        session.add(task)
        session.commit()

    return ToolResult(
        success=True,
        message=f"已创建补货任务 {task.task_id}",
        output={"task_id": task.task_id},
    )
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_tool_registry.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/tools tests/test_tool_registry.py
git commit -m "feat: execute approved restock actions"
```

### Task 9: 实现 TraceLogger

**Files:**
- Create: `ecommerce_ops_agent/observability/__init__.py`
- Create: `ecommerce_ops_agent/observability/trace.py`
- Create: `tests/test_trace.py`

- [ ] **Step 1: 写 trace 测试**

```python
import json
from pathlib import Path

from ecommerce_ops_agent.observability.trace import TraceLogger


def test_trace_logger_writes_jsonl_events(tmp_path: Path):
    trace_path = tmp_path / "run.jsonl"
    logger = TraceLogger(trace_path)

    logger.write("tick_started", {"run_id": "RUN-1"})
    logger.write("tick_finished", {"alerts": 2})

    lines = trace_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    assert json.loads(lines[0])["event_type"] == "tick_started"
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_trace.py -v
```

Expected:

```text
FAIL，因为 TraceLogger 还不存在
```

- [ ] **Step 3: 实现 TraceLogger**

```python
import json
from datetime import datetime
from pathlib import Path


class TraceLogger:
    def __init__(self, trace_path: Path) -> None:
        self.trace_path = trace_path
        self.trace_path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event_type: str, payload: dict) -> None:
        event = {
            "timestamp": datetime.utcnow().isoformat(),
            "event_type": event_type,
            "payload": payload,
        }
        with self.trace_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(event, ensure_ascii=False) + "\n")
```

- [ ] **Step 4: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_trace.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 5: 提交**

```powershell
git add ecommerce_ops_agent/observability tests/test_trace.py
git commit -m "feat: add jsonl trace logger"
```

### Task 10: 串起 `agent tick`

**Files:**
- Create: `ecommerce_ops_agent/app.py`
- Modify: `ecommerce_ops_agent/cli.py`
- Create: `tests/test_tick_flow.py`

- [ ] **Step 1: 写端到端 tick 测试**

```python
from pathlib import Path

from ecommerce_ops_agent.app import run_tick
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_run_tick_returns_alerts_and_actions(tmp_path: Path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    result = run_tick(db_path=db_path, trace_path=trace_path)

    assert len(result.alerts) >= 1
    assert len(result.actions) >= 1
    assert trace_path.exists()
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_tick_flow.py -v
```

Expected:

```text
FAIL，因为 run_tick 还不存在
```

- [ ] **Step 3: 实现 run_tick**

```python
from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.agent.planner import RuleBasedPlanner
from ecommerce_ops_agent.agent.schemas import ActionProposal, Alert
from ecommerce_ops_agent.detectors.inventory_risk import InventoryRiskDetector
from ecommerce_ops_agent.gateway.data_gateway import DataGateway
from ecommerce_ops_agent.guardrails.policy import GuardrailPolicy
from ecommerce_ops_agent.observability.trace import TraceLogger


class TickResult(BaseModel):
    alerts: list[Alert]
    actions: list[ActionProposal]


def run_tick(db_path: Path, trace_path: Path) -> TickResult:
    trace = TraceLogger(trace_path)
    trace.write("tick_started", {"db_path": str(db_path)})

    context = DataGateway(db_path).load_inventory_context()
    alerts = InventoryRiskDetector().detect(context)
    actions = RuleBasedPlanner().plan(alerts)

    guardrail = GuardrailPolicy()
    guarded_actions = []
    for action in actions:
        decision = guardrail.check(action)
        trace.write(
            "guardrail_checked",
            {
                "action_id": action.action_id,
                "allowed": decision.allowed,
                "requires_approval": decision.requires_approval,
                "reason": decision.reason,
            },
        )
        if decision.allowed:
            action.requires_approval = decision.requires_approval
            guarded_actions.append(action)

    trace.write("tick_finished", {"alerts": len(alerts), "actions": len(guarded_actions)})
    return TickResult(alerts=alerts, actions=guarded_actions)
```

- [ ] **Step 4: 给 CLI 加 tick 命令**

```python
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from ecommerce_ops_agent.app import run_tick
from ecommerce_ops_agent.data.seed import seed_demo_data

app = typer.Typer(help="E-commerce Ops Agent CLI")
console = Console()


@app.command()
def version() -> None:
    typer.echo("E-commerce Ops Agent v0.1.0")


@app.command()
def seed(db_path: Path = Path("data/ecommerce_agent.db")) -> None:
    seed_demo_data(db_path)
    typer.echo(f"Seeded demo data into {db_path}")


@app.command()
def tick(
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    result = run_tick(db_path=db_path, trace_path=trace_path)
    table = Table(title="Inventory Risk Alerts")
    table.add_column("Alert")
    table.add_column("Severity")
    table.add_column("SKU")
    table.add_column("Reason")
    for alert in result.alerts:
        table.add_row(alert.alert_id, alert.severity, alert.target_ref, alert.reason)
    console.print(table)
    console.print(f"Generated {len(result.actions)} action proposal(s).")


if __name__ == "__main__":
    app()
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_tick_flow.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 手动运行 CLI**

Run:

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli tick
```

Expected:

```text
CLI 输出库存风险表格，并显示生成了 action proposal
```

- [ ] **Step 7: 提交**

```powershell
git add ecommerce_ops_agent/app.py ecommerce_ops_agent/cli.py tests/test_tick_flow.py
git commit -m "feat: run inventory risk tick workflow"
```

### Task 11: 实现 approve/reject 动作审批

**Files:**
- Modify: `ecommerce_ops_agent/app.py`
- Modify: `ecommerce_ops_agent/cli.py`
- Create: `tests/test_approval_flow.py`

- [ ] **Step 1: 写审批测试**

```python
from pathlib import Path

from sqlmodel import select

from ecommerce_ops_agent.app import approve_action, run_tick
from ecommerce_ops_agent.data.database import get_session, init_db
from ecommerce_ops_agent.data.models import OpsTask
from ecommerce_ops_agent.data.seed import seed_demo_data


def test_approve_action_executes_restock_task(tmp_path: Path):
    db_path = tmp_path / "test.db"
    trace_path = tmp_path / "trace.jsonl"
    init_db(db_path)
    seed_demo_data(db_path)

    tick_result = run_tick(db_path=db_path, trace_path=trace_path)
    action_id = tick_result.actions[0].action_id

    result = approve_action(db_path=db_path, trace_path=trace_path, action_id=action_id)

    assert result.success is True
    with get_session(db_path) as session:
        tasks = session.exec(select(OpsTask)).all()
    assert len(tasks) == 1
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_approval_flow.py -v
```

Expected:

```text
FAIL，因为 approve_action 还不存在
```

- [ ] **Step 3: 实现 approve_action**

```python
def approve_action(db_path: Path, trace_path: Path, action_id: str):
    trace = TraceLogger(trace_path)
    tick_result = run_tick(db_path=db_path, trace_path=trace_path)
    action = next((item for item in tick_result.actions if item.action_id == action_id), None)
    if action is None:
        from ecommerce_ops_agent.tools.registry import ToolResult

        return ToolResult(success=False, message=f"未找到 action {action_id}")

    result = ToolRegistry(db_path).execute(action)
    trace.write(
        "action_approved",
        {
            "action_id": action_id,
            "success": result.success,
            "message": result.message,
        },
    )
    return result
```

- [ ] **Step 4: 给 CLI 加 approve/reject**

```python
@app.command()
def approve(
    action_id: str,
    db_path: Path = Path("data/ecommerce_agent.db"),
    trace_path: Path = Path(".traces/latest.jsonl"),
) -> None:
    result = approve_action(db_path=db_path, trace_path=trace_path, action_id=action_id)
    console.print(result.message)


@app.command()
def reject(action_id: str) -> None:
    console.print(f"Rejected action {action_id}")
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_approval_flow.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 手动验证**

Run:

```powershell
python -m ecommerce_ops_agent.cli seed
python -m ecommerce_ops_agent.cli tick
python -m ecommerce_ops_agent.cli approve ACT-RESTOCK-SKU-A
```

Expected:

```text
创建补货任务 TASK-ACT-RESTOCK-SKU-A
```

- [ ] **Step 7: 提交**

```powershell
git add ecommerce_ops_agent/app.py ecommerce_ops_agent/cli.py tests/test_approval_flow.py
git commit -m "feat: approve and execute restock actions"
```

### Task 12: 实现端到端 EvalRunner

**Files:**
- Create: `ecommerce_ops_agent/evals/__init__.py`
- Create: `ecommerce_ops_agent/evals/cases.py`
- Create: `ecommerce_ops_agent/evals/runner.py`
- Modify: `ecommerce_ops_agent/cli.py`
- Create: `tests/test_eval_runner.py`

- [ ] **Step 1: 写 eval 测试**

```python
from pathlib import Path

from ecommerce_ops_agent.evals.runner import run_evals


def test_eval_runner_reports_expected_stockout_case(tmp_path: Path):
    result = run_evals(tmp_path)

    assert result.total == 1
    assert result.passed == 1
    assert result.failed == 0
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_eval_runner.py -v
```

Expected:

```text
FAIL，因为 run_evals 还不存在
```

- [ ] **Step 3: 定义 eval case**

```python
from pydantic import BaseModel


class EvalCase(BaseModel):
    case_id: str
    expected_alert_target: str
    expected_severity: str
    expected_action_type: str


DEFAULT_CASES = [
    EvalCase(
        case_id="stockout_priority_sku",
        expected_alert_target="SKU-A",
        expected_severity="high",
        expected_action_type="create_restock_task",
    )
]
```

- [ ] **Step 4: 实现 EvalRunner**

```python
from pathlib import Path

from pydantic import BaseModel

from ecommerce_ops_agent.app import run_tick
from ecommerce_ops_agent.data.database import init_db
from ecommerce_ops_agent.data.seed import seed_demo_data
from ecommerce_ops_agent.evals.cases import DEFAULT_CASES


class EvalResult(BaseModel):
    total: int
    passed: int
    failed: int
    details: list[dict]


def run_evals(work_dir: Path) -> EvalResult:
    details = []
    passed = 0
    for case in DEFAULT_CASES:
        db_path = work_dir / f"{case.case_id}.db"
        trace_path = work_dir / f"{case.case_id}.jsonl"
        init_db(db_path)
        seed_demo_data(db_path)
        tick_result = run_tick(db_path=db_path, trace_path=trace_path)

        alert_match = any(
            alert.target_ref == case.expected_alert_target
            and alert.severity == case.expected_severity
            for alert in tick_result.alerts
        )
        action_match = any(
            action.action_type == case.expected_action_type
            and action.target_ref == case.expected_alert_target
            for action in tick_result.actions
        )
        ok = alert_match and action_match
        if ok:
            passed += 1
        details.append(
            {
                "case_id": case.case_id,
                "passed": ok,
                "alert_match": alert_match,
                "action_match": action_match,
            }
        )

    return EvalResult(
        total=len(DEFAULT_CASES),
        passed=passed,
        failed=len(DEFAULT_CASES) - passed,
        details=details,
    )
```

- [ ] **Step 5: 给 CLI 加 eval 命令**

```python
@app.command()
def eval(work_dir: Path = Path(".eval-runs")) -> None:
    result = run_evals(work_dir)
    console.print(f"Eval: {result.passed}/{result.total} passed, {result.failed} failed")
```

- [ ] **Step 6: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_eval_runner.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 7: 手动验证 eval**

Run:

```powershell
python -m ecommerce_ops_agent.cli eval
```

Expected:

```text
Eval: 1/1 passed, 0 failed
```

- [ ] **Step 8: 提交**

```powershell
git add ecommerce_ops_agent/evals ecommerce_ops_agent/cli.py tests/test_eval_runner.py
git commit -m "feat: add end-to-end eval runner"
```

### Task 13: 实现业务 MemoryStore

**Files:**
- Create: `ecommerce_ops_agent/memory/__init__.py`
- Create: `ecommerce_ops_agent/memory/store.py`
- Create: `memory/store_profile.md`
- Create: `memory/policies.yaml`
- Create: `memory/suppliers.yaml`
- Create: `memory/sku_notes.yaml`
- Create: `memory/pending_memory.md`
- Create: `memory/decision_history.jsonl`
- Create: `tests/test_memory_store.py`

- [ ] **Step 1: 写 MemoryStore 测试**

```python
from pathlib import Path

from ecommerce_ops_agent.memory.store import MemoryStore


def test_memory_store_loads_sku_notes(tmp_path: Path):
    memory_dir = tmp_path / "memory"
    memory_dir.mkdir()
    (memory_dir / "sku_notes.yaml").write_text(
        "SKU-A:\n  priority: true\n  note: 高毛利重点品\n",
        encoding="utf-8",
    )

    store = MemoryStore(memory_dir)
    notes = store.load_sku_notes()

    assert notes["SKU-A"]["priority"] is True
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_memory_store.py -v
```

Expected:

```text
FAIL，因为 MemoryStore 还不存在
```

- [ ] **Step 3: 实现 MemoryStore**

```python
from pathlib import Path
from typing import Any

import yaml


class MemoryStore:
    def __init__(self, memory_dir: Path = Path("memory")) -> None:
        self.memory_dir = memory_dir

    def load_yaml(self, filename: str) -> dict[str, Any]:
        path = self.memory_dir / filename
        if not path.exists():
            return {}
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data or {}

    def load_sku_notes(self) -> dict[str, Any]:
        return self.load_yaml("sku_notes.yaml")
```

- [ ] **Step 4: 创建默认 memory 文件**

```yaml
# memory/sku_notes.yaml
SKU-A:
  priority: true
  note: 高毛利重点品，缺货风险需要优先处理
SKU-B:
  priority: false
  note: 普通长尾品，低风险告警可延后处理
SKU-C:
  priority: true
  note: 新品，销量波动时需要人工复核
```

```yaml
# memory/policies.yaml
inventory:
  high_risk_requires_approval: true
  allow_auto_restock: false
```

```yaml
# memory/suppliers.yaml
SUP-1:
  note: 常规供应商，平均交期约 7 天
```

```markdown
<!-- memory/store_profile.md -->
# Store Profile

这是一个通用 demo 店铺，不包含真实公司业务数据。
```

```markdown
<!-- memory/pending_memory.md -->
# Pending Memory

候选记忆先写在这里，确认后再进入长期业务记忆。
```

```json
```

`memory/decision_history.jsonl` 第一版创建为空文件。

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_memory_store.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/memory memory tests/test_memory_store.py
git commit -m "feat: add business memory store"
```

### Task 14: 实现 trace summary 和监控摘要

**Files:**
- Create: `ecommerce_ops_agent/observability/metrics.py`
- Modify: `ecommerce_ops_agent/cli.py`
- Create: `tests/test_metrics.py`

- [ ] **Step 1: 写 metrics 测试**

```python
from pathlib import Path

from ecommerce_ops_agent.observability.trace import TraceLogger
from ecommerce_ops_agent.observability.metrics import summarize_trace


def test_summarize_trace_counts_events(tmp_path: Path):
    trace_path = tmp_path / "trace.jsonl"
    logger = TraceLogger(trace_path)
    logger.write("tick_started", {})
    logger.write("tick_finished", {"alerts": 2, "actions": 1})

    summary = summarize_trace(trace_path)

    assert summary["tick_started"] == 1
    assert summary["tick_finished"] == 1
    assert summary["latest_alerts"] == 2
```

- [ ] **Step 2: 运行测试，确认失败**

Run:

```powershell
python -m pytest tests/test_metrics.py -v
```

Expected:

```text
FAIL，因为 summarize_trace 还不存在
```

- [ ] **Step 3: 实现 summarize_trace**

```python
import json
from pathlib import Path


def summarize_trace(trace_path: Path) -> dict:
    summary: dict[str, int] = {}
    latest_alerts = 0
    latest_actions = 0

    if not trace_path.exists():
        return {"latest_alerts": 0, "latest_actions": 0}

    for line in trace_path.read_text(encoding="utf-8").splitlines():
        event = json.loads(line)
        event_type = event["event_type"]
        summary[event_type] = summary.get(event_type, 0) + 1
        if event_type == "tick_finished":
            payload = event.get("payload", {})
            latest_alerts = int(payload.get("alerts", 0))
            latest_actions = int(payload.get("actions", 0))

    summary["latest_alerts"] = latest_alerts
    summary["latest_actions"] = latest_actions
    return summary
```

- [ ] **Step 4: 给 CLI 加 trace-summary**

```python
@app.command("trace-summary")
def trace_summary(trace_path: Path = Path(".traces/latest.jsonl")) -> None:
    summary = summarize_trace(trace_path)
    console.print(summary)
```

- [ ] **Step 5: 运行测试，确认通过**

Run:

```powershell
python -m pytest tests/test_metrics.py -v
```

Expected:

```text
1 passed
```

- [ ] **Step 6: 提交**

```powershell
git add ecommerce_ops_agent/observability/metrics.py ecommerce_ops_agent/cli.py tests/test_metrics.py
git commit -m "feat: summarize agent trace metrics"
```

### Task 15: 写中文文档

**Files:**
- Create: `docs/architecture-cn.md`
- Create: `docs/workflow-cn.md`
- Modify: `README.md`

- [ ] **Step 1: 写架构文档**

`docs/architecture-cn.md` 必须包含：

```text
1. 这个 Agent 解决什么问题
2. 为什么第一版不用 LangGraph / Rivet
3. workflow-first 是什么意思
4. Harness 有哪些组件
5. DataGateway / Detector / Planner / Guardrail / ToolRegistry / TraceLogger / EvalRunner 分别做什么
6. 第一版 sandbox 怎么做
7. 后续怎么扩展 MCP / reflection / 订单 / 退款
```

- [ ] **Step 2: 写工作流文档**

`docs/workflow-cn.md` 必须按运行顺序解释：

```text
agent seed
agent tick
agent approve
agent eval
agent trace-summary
```

每一节都要写：

```text
用户看到什么
系统内部做什么
涉及哪些代码文件
为什么这样设计
```

- [ ] **Step 3: 更新 README**

README 必须包含：

```text
项目定位
快速开始
命令列表
第一版能力
不做什么
参考资料
```

- [ ] **Step 4: 提交**

```powershell
git add README.md docs/architecture-cn.md docs/workflow-cn.md
git commit -m "docs: explain ecommerce ops agent architecture"
```

## 7. 第二阶段 Roadmap

第一版完成后，再考虑这些能力：

```text
订单履约异常 detector
退款/退货风险 detector
供应商可靠性 memory
自然语言 ask 意图路由
LLM 解释和建议生成
MCP server 包装内部 tools
reflection/dreaming 后台复盘
更完整的 monitor report
LangGraph 评估
```

## 8. 验收标准

第一版完成时，必须满足：

- `python -m ecommerce_ops_agent.cli seed` 可以生成假数据。
- `python -m ecommerce_ops_agent.cli tick` 可以发现库存风险。
- `python -m ecommerce_ops_agent.cli approve ACT-RESTOCK-SKU-A` 可以创建补货任务。
- `python -m ecommerce_ops_agent.cli eval` 至少 1 个端到端场景通过。
- `python -m ecommerce_ops_agent.cli trace-summary` 可以输出运行摘要。
- 所有测试通过。
- README 和中文架构文档能让不了解 Agent 的人读懂项目。

## 9. 自查清单

- [ ] 第一版没有使用大型 Agent 编排框架。
- [ ] 所有写操作都经过工具注册。
- [ ] 高风险动作必须人工确认。
- [ ] trace 能解释 Agent 为什么这么判断。
- [ ] eval 能证明 Agent 不是只会输出文本。
- [ ] 项目不包含真实公司数据。
- [ ] 公司 ORM 只作为结构参考，没有复制敏感命名和数据。
