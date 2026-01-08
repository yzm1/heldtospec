# Planning Document: UniqueKeyCheck Metric

**Task ID:** 3.3.9  
**Complexity:** Medium  
**Priority:** Should  
**Owner:** A1  
**Dependencies:** 3.2.2 (completed)

## Objective

Add a parameterized metric that evaluates whether a set of columns forms a unique key (i.e., primary-key-like uniqueness).

## Metric Definition

- Metric name: `unique_key_check`
- Location: `src/metrics/validity_checks.py`
- Signature: `unique_key_check(df: pl.LazyFrame, columns: list) -> float | None`
- `param_schema`:
  - `columns`: required `list` (expected to be list of strings)

## Behavior

- Operates on the full slice LazyFrame (intended for aggregate/slice strategies).
- If `columns` is empty: raise `ValueError`.
- If any requested column is missing from schema: return `None`.
- Compute:
  - total rows = N
  - unique rows by key columns = U (after dropping nulls in key columns)
  - score = (U / N_non_null_keys) * 100
- If there are no rows with non-null keys (N_non_null_keys == 0): return `100.0`.

## Tests

- Add a small unit test in `tests/unit/metrics/test_metrics_validity.py`:
  - dataset with duplicate keys => score < 100
  - dataset with unique keys => 100
  - missing column => None
  - empty columns => ValueError

## Acceptance Criteria

- Metric is registered with correct schema.
- Unit tests pass.
- No regressions.
