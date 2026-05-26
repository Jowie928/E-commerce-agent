# V1.1 Explainable Inventory Agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add deterministic SKU explanations and clearer tick summaries to the current inventory agent.

**Architecture:** Keep rule-based detection and planning as the source of truth. Add a focused explainer layer that derives human-readable evidence from the same `InventoryContext`, alerts, actions, and guardrail decisions. Do not add LLM or external APIs in V1.1.

**Tech Stack:** Python, Typer, Rich, SQLModel, Pydantic, pytest, JSONL trace.

---

### Task 1: Add TickSummary and InventoryExplanation tests

**Files:**
- Modify: `tests/test_tick_flow.py`
- Create: `tests/test_explainer.py`
- Modify: `tests/test_cli.py`

- [ ] Write failing tests for tick summary counts.
- [ ] Write failing tests for `explain_sku` evidence for `SKU-A`.
- [ ] Write failing CLI test for `explain SKU-A`.
- [ ] Run the tests and confirm they fail because V1.1 objects and commands do not exist.

### Task 2: Implement deterministic inventory explainer

**Files:**
- Modify: `ecommerce_ops_agent/agent/schemas.py`
- Create: `ecommerce_ops_agent/agent/explainer.py`
- Modify: `ecommerce_ops_agent/app.py`

- [ ] Add `TickSummary` and `InventoryExplanation` schemas.
- [ ] Add `InventoryExplainer.explain(context, sku)`.
- [ ] Add `explain_sku(db_path, trace_path, sku)`.
- [ ] Run explainer and tick tests until they pass.

### Task 3: Wire CLI output and docs

**Files:**
- Modify: `ecommerce_ops_agent/cli.py`
- Modify: `README.md`
- Modify: `docs/workflow-cn.md`
- Modify: `docs/architecture-cn.md`

- [ ] Print tick summary before alert table.
- [ ] Add `explain` command output.
- [ ] Document V1.1 `explain`.
- [ ] Run full tests.
- [ ] Manually verify `seed`, `tick`, `explain SKU-A`, `approve`, `eval`, and `trace-summary`.
