# Task 4.2.6: Implement resolve_columns() Helper Function

**Task ID**: 4.2.6  
**Depends on**: 4.2.3 (regex-based column filtering) ✓  
**Complexity**: Medium  
**Priority**: Should  
**Owner**: A1

## Overview

Extract the common column resolution logic into a reusable `resolve_columns()` helper function to reduce duplication and improve maintainability.

## Current State

The `_apply_column_filters()` method in `ViewStrategy` base class provides column filtering with regex support. It's currently called in 3 locations:

1. **ColumnGlobalStrategy.generate_slices()** (line ~253)
   - Simple case: filters all available columns
   - Usage: `self._apply_column_filters(available_columns, opts.columns, opts.exclude_columns)`

2. **GroupedColumnIterativeStrategy.generate_slices()** (line ~323)
   - Complex case: excludes structural columns (id_col, order_col) from filtering
   - Applies filters only to non-structural columns
   - Always includes structural columns in final result
   - Usage: filters `filterable_cols` (structural excluded), then adds structural back

3. **BaseRangeSliceStrategy.generate_slices()** (line ~391)
   - Medium case: applies filters to columns within a range slice
   - Usage: filters `columns_in_range` after getting slice

## Analysis

### Pattern Identified

All call sites follow this pattern:
```python
# 1. Get available columns (with optional pre-processing)
# 2. Apply column filters
filtered = self._apply_column_filters(cols, opts.columns, opts.exclude_columns)
# 3. Handle empty result (warning + fallback)
# 4. Select filtered columns in dataframe
```

### Key Differences

- **GroupedColumnIterative**: Excludes structural columns from filtering, adds them back
- **BaseRangeSlice**: Works on subset from column_range
- **ColumnGlobal**: Simplest case, no special handling

## Proposed Solution

### Option A: Enhanced Helper Method (RECOMMENDED)

Add a new helper method `resolve_columns()` that handles the complete pattern including structural column handling:

```python
def resolve_columns(
    self,
    df: pl.LazyFrame,
    columns: list[str] | None,
    exclude_columns: list[str] | None,
    protected_columns: set[str] | None = None,
    column_subset: list[str] | None = None,
) -> list[str]:
    """Resolve which columns to include in analysis.
    
    Applies include/exclude filters while protecting structural columns.
    
    Args:
        df: The LazyFrame to get columns from
        columns: Patterns to include (None = include all)
        exclude_columns: Patterns to exclude (None = exclude none)
        protected_columns: Columns that should never be filtered out (e.g., id_col)
        column_subset: Pre-filtered subset to apply filters to (e.g., from range)
    
    Returns:
        List of column names after applying filters
    """
    protected = protected_columns or set()
    
    # Get initial column list
    if column_subset is not None:
        available = column_subset
    else:
        available = df.collect_schema().names()
    
    # Separate protected from filterable
    filterable = [col for col in available if col not in protected]
    
    # Apply filters to filterable columns only
    filtered = self._apply_column_filters(filterable, columns, exclude_columns)
    
    # Return protected + filtered
    return list(protected) + filtered
```

### Option B: Keep Current Structure

Don't create resolve_columns(), just document the pattern. The current duplication is minimal (3 call sites) and each has slightly different needs.

**Decision: Proceed with Option A** - The pattern is clear enough and the helper will make future strategy additions easier.

## Implementation Plan

### Step 1: Add resolve_columns() Method

Add the new method to `ViewStrategy` base class after `_apply_column_filters()` (around line 190).

Key features:
- Default to all df columns if no subset provided
- Handle protected columns (for structural columns)
- Reuse existing `_apply_column_filters()` for core logic
- Return empty list if no columns remain (callers already handle this)

### Step 2: Update ColumnGlobalStrategy

**Before:**
```python
available_columns = df.collect_schema().names()
filtered_columns = self._apply_column_filters(
    available_columns, opts.columns, opts.exclude_columns
)
```

**After:**
```python
filtered_columns = self.resolve_columns(
    df, opts.columns, opts.exclude_columns
)
```

### Step 3: Update GroupedColumnIterativeStrategy

**Before:**
```python
available_columns = df.collect_schema().names()
structural_cols = {opts.id_col, opts.order_col}
filterable_cols = [col for col in available_columns if col not in structural_cols]
filtered_cols = self._apply_column_filters(
    filterable_cols, opts.columns, opts.exclude_columns
)
final_columns = list(structural_cols) + filtered_cols
```

**After:**
```python
structural_cols = {opts.id_col, opts.order_col}
final_columns = self.resolve_columns(
    df, opts.columns, opts.exclude_columns, protected_columns=structural_cols
)
```

### Step 4: Update BaseRangeSliceStrategy

**Before:**
```python
columns_in_range = slice_df.collect_schema().names()
filtered_columns = self._apply_column_filters(
    columns_in_range, opts.columns, opts.exclude_columns
)
```

**After:**
```python
filtered_columns = self.resolve_columns(
    slice_df, opts.columns, opts.exclude_columns
)
```

## Testing Strategy

### Unit Tests (new file: tests/unit/test_resolve_columns.py)

1. **test_resolve_columns_basic**
   - No filters → returns all columns
   - With include filter → returns only matching columns
   - With exclude filter → returns all except matching

2. **test_resolve_columns_with_protected**
   - Protected columns always returned even if excluded
   - Protected columns not affected by include filter

3. **test_resolve_columns_with_subset**
   - column_subset parameter limits scope
   - Filters apply only within subset

4. **test_resolve_columns_regex_patterns**
   - Regex patterns work in include filter
   - Regex patterns work in exclude filter

### Integration Tests (existing tests should pass)

All existing tests for the 3 strategy classes should pass without modification, confirming:
- ColumnGlobalStrategy still filters correctly
- GroupedColumnIterativeStrategy preserves structural columns
- SliceColumnIterativeStrategy/SliceAggregateStrategy work with ranges

Run:
```bash
pytest tests/unit/test_view_strategies.py -v
pytest tests/integration/test_pipeline_flow.py -v
```

## Success Criteria

✅ New `resolve_columns()` method added to ViewStrategy base class  
✅ All 3 call sites updated to use new method  
✅ Code is more maintainable (pattern centralized)  
✅ All existing tests pass  
✅ New unit tests added for resolve_columns() edge cases  
✅ No behavior changes (refactor only)

## Risks & Mitigation

**Risk**: Breaking existing behavior in edge cases  
**Mitigation**: Comprehensive testing of protected columns + existing integration tests

**Risk**: New method signature too complex  
**Mitigation**: Use sensible defaults (protected_columns=None, column_subset=None)

## Estimated Effort

- Implementation: 30 minutes
- Testing: 45 minutes
- **Total: ~1.5 hours**
