# Plan for Views Coverage (Task 6.2.6)

## Objective
Increase test coverage for `src/quivra/view_helpers.py` (formerly `views.py`) from 37% to >85%.

## Current State
- `_range` function is well-tested (6 tests).
- `vertical_iter`, `vertical_multi`, `horizontal`, `horizontal_slice_aggregate`, and `impact` are completely untested.

## Strategy
Add unit tests to `tests/unit/test_views_helpers.py` covering the following scenarios:

### 1. `vertical_iter`
- **Happy Path**: Valid `id_col` and `order_col`, verify groups are yielded correctly and sorted.
- **Error Cases**:
    - Missing `id_col`.
    - Missing `order_col`.
    - Exception during grouping (mocking `group_by` to raise).

### 2. `vertical_multi`
- **Happy Path**: Verify it yields the full DataFrame once.

### 3. `horizontal`
- **Happy Path**: Valid range, verify it yields the sliced DataFrame.
- **Error Cases**:
    - `ConfigError` from `_range` (should propagate).
    - Other exceptions (should be wrapped in `ViewError`).

### 4. `horizontal_slice_aggregate`
- **Happy Path**: Valid range, verify it yields sliced DataFrame and correct metadata.
- **Error Cases**:
    - `ConfigError` from `_range` (should propagate).
    - Other exceptions (should be wrapped in `ViewError`).

### 5. `impact`
- **Happy Path**:
    - No grouping: Yields (X, y) for each target.
    - With grouping: Yields (X, y) for each group and target.
- **Edge Cases**:
    - Target also in predictors (warning check).
- **Error Cases**:
    - Missing columns (predictors, targets, or group_by).
    - Exception during processing (should be wrapped in `ViewError`).

## Implementation Steps
1.  Modify `tests/unit/test_views_helpers.py` to add the new test classes/functions.
2.  Run tests and check coverage.
3.  Refine if necessary.
