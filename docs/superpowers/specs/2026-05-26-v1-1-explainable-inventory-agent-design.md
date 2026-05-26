# V1.1 Explainable Inventory Agent Design

## Goal

V1.1 makes the current inventory agent easier to understand without expanding the business domain. It keeps the same controlled workflow, but adds structured explanations for SKU risk and clearer `tick` output.

## Scope

V1.1 includes:

- A deterministic `InventoryExplanation` object for a SKU.
- An `explain SKU` CLI command.
- A clearer `tick` summary that reports scanned SKUs, alerts, high-risk alerts, and action proposals.
- Tests that verify explanations cite concrete inventory evidence.
- Documentation updates for `explain`.

V1.1 excludes:

- Real company databases.
- Order, refund, return, or supplier detector expansion.
- MCP server wrapping.
- Reflection/dreaming.
- LangGraph or any large orchestration framework.
- LLM API integration. LLM wording can be added later, but V1.1 explanations are deterministic and evidence-based.

## Architecture

The rule layer remains the source of truth. `DataGateway` loads inventory context, `InventoryRiskDetector` identifies alerts, `RuleBasedPlanner` produces action proposals, and `GuardrailPolicy` enforces approval. The new explainer reads the same context and derived alerts/actions to produce a structured explanation; it does not decide risk or execute tools.

## Components

- `InventoryExplanation`: schema with SKU, stock, sales, stockout days, lead time, risk gap, recommended action, approval status, evidence, and rendered explanation text.
- `InventoryExplainer`: deterministic service that builds `InventoryExplanation` from `InventoryContext`.
- `explain_sku`: app-level workflow that loads context, calls the explainer, writes a trace event, and returns the explanation.
- CLI `explain`: prints a focused, readable explanation for one SKU.
- `TickSummary`: summary attached to `TickResult` and printed by `tick`.

## Data Flow

`explain SKU-A` runs:

```text
DataGateway.load_inventory_context
  -> InventoryExplainer.explain
  -> InventoryRiskDetector.detect
  -> RuleBasedPlanner.plan
  -> GuardrailPolicy.check
  -> TraceLogger.write("sku_explained")
  -> CLI renders evidence and recommendation
```

## Error Handling

If the SKU is unknown, the app raises `ValueError("未找到 SKU <sku>")`. The CLI catches this and exits with a readable error.

## Testing

Tests must prove:

- `run_tick` returns a summary with scanned SKU and alert counts.
- `explain_sku` returns structured evidence for `SKU-A`, including stock, daily sales, stockout days, lead time, risk gap, and action ID.
- CLI `explain SKU-A` prints the important evidence fields.
- Existing tests still pass.
