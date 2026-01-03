# Planning Document: ColumnPercentile Metric

**Task IDs:** 3.3.5, 3.3.15  
**Complexity:** Medium (3.3.5), Low (3.3.15)  
**Priority:** Should  
**Owner:** A1  
**Dependencies:** 3.2.2 (completed)

## Objective

Implement a parameterized percentile metric for numeric columns (e.g., p=95) and add unit tests that cover valid and invalid percentile values.

## Current State

- Basic stats metrics live in `src/metrics/basic_stats.py`.
- Metrics are registered via `@register` (supports `param_schema`).
- Parameter injection is supported at runtime (3.2.4) by calling metric functions with `**parameters`.

## Design

### Metric API

- Metric name: `column_percentile`
- Signature: `column_percentile(df: pl.LazyFrame, p: int) -> float | None`
- `param_schema`:
  - `p`: required `int`, 0–100 inclusive, described as percentile.

### Behavior

- If the input LazyFrame has no column schema: return `None`.
- If the column is non-numeric: return `None`.
- If all values are null / no non-null numeric values: return `None`.
- If `p` is outside [0, 100]: raise `ValueError` (the evaluator will surface this as an error string; direct metric calls in tests should assert the exception).
- Percentile computation uses Polars `quantile` at $q = p/100$.

### Rationale

- Keeping `p` as an integer matches the tracker example (p=95) and typical YAML usage.
- Returning `None` for non-numeric columns aligns with other basic-stat metrics.

## Implementation Steps

1. Add `column_percentile` to `src/metrics/basic_stats.py` and register it with `param_schema`.
2. Extend `tests/unit/metrics/test_metrics_basic_stats.py`:
   - Validate p=0, p=50, p=100 on a simple numeric dataset.
   - Validate invalid p values raise `ValueError`.
   - Validate non-numeric/empty inputs return `None`.
3. Run focused pytest on updated tests.

## Acceptance Criteria

- `column_percentile` appears in the registry metadata with a correct `param_schema`.
- Unit tests cover boundary values and invalid parameter values.
- Existing tests remain green.
