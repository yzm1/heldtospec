# Task 4.3.4: Verify Strategy Consolidation (5→4)

**Task ID**: 4.3.4  
**Depends on**: 4.3.1 (consolidation implementation) ✓  
**Complexity**: Medium  
**Priority**: Should  
**Owner**: A1

## Overview

Verify that the consolidation from 5 view strategies to 4 strategies (with aliases) maintains all original capabilities and doesn't introduce regressions.

## Background

### Original Design (5 strategies)
1. `column_global` - Process all columns at once
2. `slice_column_iterative` - Iterate over column range slices
3. `grouped_column_iterative` - Group by ID, iterate over groups
4. `slice_aggregate` - Aggregate analysis over column range
5. `predictor_target_correlation` - Correlation between predictor/target sets

### Current Design (4 strategies + aliases)

**Concrete Strategy Classes:**
1. `ColumnGlobalStrategy` (strategy_name: "column_global")
2. `GroupedColumnIterativeStrategy` (strategy_name: "grouped_column_iterative")
3. `SliceColumnIterativeStrategy` (strategy_name: "slice_column_iterative")
4. `SliceAggregateStrategy` (strategy_name: "slice_aggregate")
5. `PredictorTargetCorrelationStrategy` (strategy_name: "predictor_target_correlation")

**Alias Mapping** (for simpler names):
```python
STRATEGY_ALIASES = {
    "columns": "column_global",
    "grouped": "grouped_column_iterative",
    "aggregate": "slice_aggregate",
}
```

**Deprecated Names** (with warnings):
```python
DEPRECATED_STRATEGIES = {
    "slice_column_iterative": "columns",
    "grouped_column_iterative": "grouped",
    "slice_aggregate": "aggregate",
    "column_global": "columns",
}
```

### Key Insight

The "consolidation" appears to be **naming/interface consolidation**, not code removal:
- Still 5 concrete strategy classes (correct - we need all 5 capabilities)
- Aliases provide 4 simpler names: `columns`, `grouped`, `aggregate`, `predictor_target_correlation`
- Deprecated names provide backward compatibility with warnings
- `slice_column_iterative` was merged conceptually into `columns` naming (but still exists)

**Question to verify**: Should `slice_column_iterative` be considered redundant with `column_global`? Or do they serve different purposes?

## Analysis of Current State

### 1. Count Verification

From `/workspaces/quivra/src/quivra/views/strategies.py`:

**Concrete strategies**: 5
- ColumnGlobalStrategy
- GroupedColumnIterativeStrategy  
- SliceColumnIterativeStrategy
- SliceAggregateStrategy
- PredictorTargetCorrelationStrategy

**Abstract base**: 1
- BaseRangeSliceStrategy (parent of SliceColumnIterative and SliceAggregate)

**Public-facing names via aliases**: 4
- `columns` → ColumnGlobalStrategy
- `grouped` → GroupedColumnIterativeStrategy
- `aggregate` → SliceAggregateStrategy
- `predictor_target_correlation` → PredictorTargetCorrelationStrategy

**Missing from aliases**: `slice_column_iterative` (deprecated in favor of `columns`)

### 2. Capability Differences

Need to verify these are truly distinct capabilities:

**ColumnGlobal** (`columns`):
- Processes entire dataframe with all columns at once
- Applies column filters (include/exclude)
- One slice: full filtered dataset

**SliceColumnIterative** (deprecated → `columns`?):
- Processes a **range** of columns (start_col,end_col)
- Then applies filters within that range
- Still one slice, but **subset** of columns
- **This is different from ColumnGlobal!**

### 3. Identified Issue

The deprecation mapping suggests `slice_column_iterative` → `columns`, but these have different capabilities:
- `slice_column_iterative` = column range slicing + optional filters
- `column_global` (`columns`) = all columns + optional filters

**This needs verification**: Can `columns` alias handle column_range_str parameter?

## Verification Strategy

### Phase 1: Understand the Intended Consolidation

**Investigate:**
1. Read task 4.3.1 description from TASK_TRACKER.md
2. Check git history or related docs for consolidation intent
3. Determine if `slice_column_iterative` was meant to be merged or just renamed

**Possible outcomes:**
- A) `slice_column_iterative` should be removed (its use cases covered by `columns` + filters)
- B) `slice_column_iterative` should remain but with new alias
- C) Consolidation was naming-only (5 classes → 4 public names)

### Phase 2: Test Current Behavior

Create comprehensive tests to verify:

#### Test 1: All Strategy Names Resolve
```python
def test_all_strategy_names_resolve():
    """Verify all 9 names (5 internal + 4 aliases) resolve correctly."""
    # Aliases should resolve
    assert get_view_strategy_instance("columns")
    assert get_view_strategy_instance("grouped")
    assert get_view_strategy_instance("aggregate")
    assert get_view_strategy_instance("predictor_target_correlation")
    
    # Internal names should still work
    assert get_view_strategy_instance("column_global")
    assert get_view_strategy_instance("grouped_column_iterative")
    assert get_view_strategy_instance("slice_column_iterative")
    assert get_view_strategy_instance("slice_aggregate")
```

#### Test 2: Deprecated Names Warn
```python
def test_deprecated_names_issue_warnings():
    """Verify deprecated names emit DeprecationWarning."""
    deprecated = ["slice_column_iterative", "grouped_column_iterative", 
                  "slice_aggregate", "column_global"]
    for name in deprecated:
        with pytest.warns(DeprecationWarning):
            get_view_strategy_instance(name)
```

#### Test 3: Capability Coverage
```python
def test_all_capabilities_covered():
    """Verify each unique capability has a strategy."""
    capabilities = [
        # Global analysis
        ("columns", {"task_name": "test", "strategy_options": {}}),
        
        # Column range slicing
        ("slice_column_iterative", {
            "task_name": "test", 
            "strategy_options": {"column_range": "col1,col3"}
        }),
        
        # Grouped iteration
        ("grouped", {
            "task_name": "test",
            "strategy_options": {"id_col": "id", "order_col": "timestamp"}
        }),
        
        # Aggregate analysis
        ("aggregate", {
            "task_name": "test",
            "strategy_options": {"column_range": "col1,col5"}
        }),
        
        # Correlation analysis
        ("predictor_target_correlation", {
            "task_name": "test",
            "strategy_options": {
                "predictor_cols": ["p1"],
                "target_cols": ["t1"]
            }
        })
    ]
    
    for strategy_name, config in capabilities:
        strategy = get_view_strategy_instance(strategy_name)
        # Verify it can generate slices (basic capability check)
        assert hasattr(strategy, 'generate_slices')
```

#### Test 4: Distinct Behaviors
```python
def test_column_global_vs_slice_column_iterative():
    """Verify ColumnGlobal and SliceColumnIterative have distinct behaviors."""
    df = pl.LazyFrame({
        "col1": [1, 2],
        "col2": [3, 4],
        "col3": [5, 6],
        "col4": [7, 8]
    })
    
    # ColumnGlobal with filters
    global_strategy = get_view_strategy_instance("columns")
    opts1 = ColumnGlobalOptions(columns=["col1", "col2"])
    slices1 = list(global_strategy.generate_slices(df, task_config, opts1))
    
    # SliceColumnIterative with range
    slice_strategy = get_view_strategy_instance("slice_column_iterative")
    opts2 = SliceColumnIterativeOptions(column_range="col1,col2")
    slices2 = list(slice_strategy.generate_slices(df, task_config, opts2))
    
    # Both should yield dataframes with col1, col2 only
    # But implementation differs (filter vs range)
    assert len(slices1) == 1
    assert len(slices2) == 1
```

### Phase 3: Documentation Verification

Check that documentation reflects consolidation:

1. **README.md** - Strategy names up-to-date?
2. **CONFIG_REFERENCE.md** - Lists 4 strategies or 5?
3. **examples/*** - Uses new aliases or old names?

### Phase 4: Example Config Validation

Run all example configs to ensure they work:
```bash
pytest tests/integration/test_example_configs.py -v
```

Check if any use deprecated strategy names.

## Implementation Plan

### Step 1: Read Task 4.3.1 Details
```bash
grep -A 10 "^| 4.3.1 " docs/TASK_TRACKER.md
```

Understand the original intent of consolidation.

### Step 2: Create Test File

Create `tests/unit/test_strategy_consolidation.py` with:
- All 4 test categories above
- Additional edge cases

### Step 3: Run Tests

```bash
pytest tests/unit/test_strategy_consolidation.py -v
```

Identify any failures or unexpected warnings.

### Step 4: Verify Documentation

Check:
- [ ] README.md lists 4 strategies
- [ ] CONFIG_REFERENCE.md uses new aliases
- [ ] PLAN.md reflects consolidation
- [ ] No examples use deprecated names

### Step 5: Check Example Configs

```bash
find examples/ -name "*.yaml" -exec grep -l "strategy:" {} \;
```

Verify they use new naming.

### Step 6: Update TASK_TRACKER.md

Mark task 4.3.4 as completed with verification results.

## Success Criteria

✅ **Naming consolidation verified**: 5 concrete classes, 4 public aliases  
✅ **All capabilities preserved**: Each original use case has a strategy  
✅ **Deprecation warnings work**: Old names trigger DeprecationWarning  
✅ **Tests pass**: No regressions in existing functionality  
✅ **Documentation updated**: All docs reference new names  
✅ **Examples validated**: Example configs use modern naming  

## Expected Findings

Based on current analysis, expect to find:

1. ✅ **Consolidation is naming-only**: 5 classes remain, 4 user-facing names
2. ✅ **All capabilities preserved**: Each original strategy still accessible
3. ⚠️ **Possible issue**: `slice_column_iterative` deprecated but not covered by `columns` alias
4. ✅ **Backward compatibility**: Old names work with warnings

## Potential Issues & Resolutions

### Issue 1: slice_column_iterative not covered by aliases

**Problem**: Deprecation suggests using `columns` instead, but `columns` → `column_global` which doesn't support `column_range`.

**Resolution options**:
1. Add alias: `"slice": "slice_column_iterative"` to keep capability accessible
2. Update deprecation message: `slice_column_iterative` → `slice` (new alias)
3. Document that `slice_column_iterative` is distinct from `columns`

### Issue 2: Confusion about "4 strategies"

**Problem**: Messaging says "4 strategies" but there are 5 concrete classes.

**Resolution**:
- Clarify: "4 primary strategies" (via aliases) + 1 specialized (predictor_target_correlation)
- Or: "5 strategies consolidated to 4 user-facing names"

## Estimated Effort

- Research & planning: 30 minutes (completed via this doc)
- Test implementation: 1 hour
- Documentation review: 30 minutes
- Issue resolution: 30 minutes
- **Total: ~2.5 hours**

## Notes

- This task is primarily **verification**, not implementation
- If issues found, may spawn new tasks for fixes
- Success means confirming consolidation is correct, OR identifying specific problems to fix
