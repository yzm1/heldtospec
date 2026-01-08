# Plan: Property-Based Tests Expansion (Tasks 6.4.5 - 6.4.6)

**Status**: Draft
**Owner**: A1
**Date**: 2026-01-03

## Objective
Enhance the robustness of Quivra's metrics by adding property-based tests for edge cases and invalid parameter handling using `hypothesis`.

## Scope
- **6.4.5**: Edge cases (1-row, all nulls, all same value).
- **6.4.6**: Parameterized metrics invalid parameter handling.

## Design

### 1. Edge Case Strategies (`tests/unit/test_metrics_properties.py`)

We will define specific Hypothesis strategies to target these edge cases:
- `single_value_strategy`: Lists with 1 element.
- `all_null_strategy`: Lists where all elements are None.
- `constant_value_strategy`: Lists where all elements are the same.

We will apply these to existing metrics (`ColumnMean`, `ColumnNullPercentage`) and new ones (`ColumnMin`, `ColumnMax`).

```python
@given(data=st.lists(st.integers(), min_size=1, max_size=1))
def test_single_value(self, data):
    ...

@given(data=st.lists(st.none(), min_size=1))
def test_all_nulls(self, data):
    ...
```

### 2. Parameterized Metrics Tests

We need to test `RegexMatch`, `RangeCheck`, `EnumCheck`.

**RegexMatch**:
- Test with invalid regex patterns (e.g., `[`, `*`).
- Test with non-string data.

**RangeCheck**:
- Test with `min > max`.
- Test with incompatible types (string vs int).

**EnumCheck**:
- Test with empty allowed values list.

We will use `st.data()` to draw parameters and data.

```python
class TestParameterizedMetricsProperties:
    @given(pattern=st.text())
    def test_regex_match_invalid_pattern(self, pattern):
        # Check if it raises re.error or handles it
        ...
```

## Implementation Steps

1.  **Update `tests/unit/test_metrics_properties.py`**:
    - Add `TestEdgeCases` class.
    - Add `TestParameterizedMetrics` class.
    - Implement tests for `RegexMatch`, `RangeCheck`, `EnumCheck`.

2.  **Refine Strategies**:
    - Ensure we generate "nasty" strings for regex testing.

## Verification
- Run `pytest tests/unit/test_metrics_properties.py`
