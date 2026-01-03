# Plan: MetricResult Migration (Tasks 3.4.4 - 3.4.6)

## Objective
Migrate the metric system to use the standardized `MetricResult` container instead of returning raw scalars. This enables metrics to return rich details (e.g., distribution stats, error messages) alongside the primary value, while maintaining backward compatibility for legacy metrics.

## Tasks

### 1. Update Evaluator (Task 3.4.5)
**File**: `src/quivra/evaluator.py`
**Goal**: Ensure the evaluator can handle both `MetricResult` objects and raw scalar returns.

*   **Logic**:
    *   In `_apply_metric_and_get_value`, check if the result is an instance of `MetricResult`.
    *   If `MetricResult`:
        *   Extract `value` for threshold checks.
        *   Store `details` and `error` in the final result dictionary.
    *   If raw value (int, float, etc.):
        *   Wrap it in `MetricResult(value=result)` implicitly or just treat as value.
        *   (Ideally, normalize everything to `MetricResult` internally).

### 2. Update Built-in Metrics (Task 3.4.4)
**Files**: `src/metrics/*.py`
**Goal**: Refactor existing metrics to return `MetricResult`.

*   **`src/metrics/basic_stats.py`**:
    *   `DataExistsInSlice`: Return `MetricResult(value=0/1)`
    *   `RowCount`: Return `MetricResult(value=count)`
    *   `ColumnNullPercentage`: Return `MetricResult(value=pct)`
    *   `ColumnMean`, `ColumnMax`, etc.: Return `MetricResult(value=stat)`
*   **`src/metrics/validity_checks.py`**:
    *   `RegexMatch`: Return `MetricResult(value=match_pct, details={"mismatched_rows": ...})`
    *   `RangeCheck`: Return `MetricResult(value=valid_pct, details={"out_of_range_count": ...})`
*   **`src/metrics/completeness.py`**:
    *   Update similarly.

### 3. Backward Compatibility Testing (Task 3.4.6)
**File**: `tests/integration/test_backward_compat.py`
**Goal**: Verify that a user-defined metric returning a raw scalar still works.

*   **Test Case**:
    *   Define a custom metric returning `int`.
    *   Register it.
    *   Run an `AnalysisTask` using it.
    *   Assert that the evaluator correctly extracts the value and reports no errors.

## Implementation Steps

1.  **Step 1**: Modify `src/quivra/evaluator.py` to support `MetricResult`.
    *   Import `MetricResult`.
    *   Update `_apply_metric_and_get_value` to handle the type check.
    *   Update `_run_analysis_task` to propagate details/errors to the final output list.

2.  **Step 2**: Create a test for backward compatibility (`tests/integration/test_backward_compat.py`).
    *   This ensures that as we migrate built-ins, we don't break the evaluator for raw returns.

3.  **Step 3**: Refactor `src/metrics/basic_stats.py`.
    *   Update return type hints.
    *   Wrap returns in `MetricResult`.

4.  **Step 4**: Refactor other metric modules (`validity_checks.py`, `completeness.py`).

5.  **Step 5**: Verify all tests pass.

## Risks
*   **Breaking Changes**: If the evaluator assumes `MetricResult` but gets a scalar (or vice versa) without a check, it will crash.
*   **Output Format**: The CLI output formatter might need adjustment if it expects a flat dictionary but now gets nested objects. (Task 2.8.1 handles serialization, but we should ensure current output doesn't break).

## Verification
*   Run `pytest tests/unit/test_evaluator.py`
*   Run `pytest tests/integration/test_backward_compat.py`
*   Run `pytest tests/metrics/`
