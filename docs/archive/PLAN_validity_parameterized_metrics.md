# Planning Document: Parameterized Validity Metrics (RangeCheck, EnumCheck, RegexMatch tests)

**Task IDs:** 3.3.7, 3.3.8, 3.3.16, 3.3.17, 3.3.18  
**Complexity:** Medium (3.3.7, 3.3.8, 3.3.16), Low (3.3.17, 3.3.18)  
**Priority:** Should  
**Owner:** A1  
**Dependencies:** 3.2.2 (param_schema), 3.2.4 (parameter injection) — both completed

## Objective

Add two new parameterized validity metrics and extend tests for parameterized validity metrics:

- `range_check`: percent of non-null values within [min, max]
- `enum_check`: percent of non-null values contained in an allowed set
- Extend tests for existing `regex_match`

## Implementation Details

### 1) `range_check`

- Location: `src/metrics/validity_checks.py`
- Registration:
  - `name`: `range_check` (function name)
  - `param_schema`:
    - `min`: required `float`
    - `max`: required `float`
- Behavior:
  - Input is a single-column `pl.LazyFrame`.
  - If schema missing: return `None`.
  - If column non-numeric: return `None`.
  - Compute over non-null values; if none, return `100.0`.
  - Inclusive bounds.

### 2) `enum_check`

- Location: `src/metrics/validity_checks.py`
- Registration:
  - `name`: `enum_check`
  - `param_schema`:
    - `allowed`: required `list`
- Behavior:
  - Input is a single-column `pl.LazyFrame`.
  - Compute percent of non-null values whose string form is in allowed.
  - If no non-null values, return `100.0`.

### 3) Tests

- File: `tests/unit/metrics/test_metrics_validity.py`
- Add tests:
  - `regex_match`:
    - simple uppercase pattern success
    - case-insensitive option
    - invalid regex raises ValueError
  - `range_check`:
    - overlapping/edge values and null handling
    - non-numeric returns None
  - `enum_check`:
    - missing allowed values -> 0% (for non-null)
    - empty non-null set -> 100%

## Notes / Risks

- YAML typing: if `min/max` are written as integers, strict type validation may reject them if schema is `float`. If this becomes painful, we can follow up with a small validator enhancement (treat `int` as acceptable for `float` params).

## Acceptance Criteria

- New metrics registered and callable.
- Tests added and passing.
- No regressions in existing metrics tests.
