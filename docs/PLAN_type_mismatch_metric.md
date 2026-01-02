# Planning Document: TypeMismatch Metric

**Task ID:** 3.3.11  
**Complexity:** Medium  
**Priority:** Could  
**Owner:** A1  
**Dependencies:** 0.3.2 (completed)

## Objective

Implement a metric that detects type mismatches in a column—specifically, values that appear to be numeric but are stored as strings, or categorical strings that contain numeric-looking content.

## Design

### Metric Definition

- Metric name: `type_mismatch_check`
- Location: `src/metrics/validity_checks.py`
- Signature: `type_mismatch_check(df: pl.LazyFrame) -> float | None`
- No parameters (not parameterized)

### Behavior

Operates on a single-column LazyFrame. Returns the percentage of non-null values that have a type mismatch:

- If column is **String**:
  - Check how many values can be parsed as numeric (using float conversion).
  - Return percentage of values that are numeric-looking strings.
  
- If column is **numeric**:
  - Check if values appear to be categorical (low cardinality, repeated values).
  - This is less clear-cut; for now, return 0.0 (no mismatch) for numeric columns.

- If column is neither String nor numeric: return `None`.

### Rationale

This is a "Could" priority task and focuses on the most common case: numeric data stored as strings. The reverse (numeric columns that should be categorical) is harder to detect reliably and less critical.

## Implementation

1. Add `type_mismatch_check` to `src/metrics/validity_checks.py`.
2. Add unit tests to `tests/unit/metrics/test_metrics_validity.py`:
   - String column with all numeric-looking values => 100%
   - String column with mixed => appropriate percentage
   - Numeric column => 0% (no mismatch)
   - Non-string/numeric => None

## Acceptance Criteria

- Metric registered and callable.
- 3-4 unit tests pass.
- No regressions.
