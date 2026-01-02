# Column Filtering Feature - Implementation Plan

**Tasks**: 4.2.1 - 4.2.5  
**Owner**: A1  
**Status**: Planning  
**Created**: 2026-01-02

---

## Overview

Add column filtering capabilities to view strategies, allowing users to:
1. Include only specific columns (by name or regex pattern)
2. Exclude specific columns (by name or regex pattern)
3. Apply filters across all view strategies consistently

---

## Current State Analysis

### Existing Strategy Options

Each strategy has its own options model (e.g., `SliceColumnIterativeOptions`). They all inherit from `BaseStrategyOptions`:

```python
# src/quivra/config.py
class BaseStrategyOptions(BaseModel):
    pass
```

Current strategy-specific options:
- `ColumnGlobalOptions`: Empty
- `GroupedColumnIterativeOptions`: id_col, order_col
- `SliceColumnIterativeOptions`: column_range
- `SliceAggregateOptions`: column_range
- `PredictorTargetCorrelationOptions`: predictor_cols, target_cols, group_by_cols

### Where Column Filtering Applies

Column filtering should apply to strategies that iterate over columns:
1. **ColumnGlobalStrategy**: Filters which columns get metrics applied
2. **SliceColumnIterativeStrategy**: Filters columns in the range
3. **GroupedColumnIterativeStrategy**: Filters columns being iterated
4. **SliceAggregateStrategy**: Filters columns in aggregate slice
5. **PredictorTargetCorrelationStrategy**: May filter predictor columns

---

## Design Decisions

### 1. Where to Add Fields

**Option A**: Add to `BaseStrategyOptions` (CHOSEN)
- ✅ Available to all strategies
- ✅ Consistent behavior across strategies
- ✅ Single source of truth
- ❌ May be unused by some strategies

**Option B**: Add to each strategy options model
- ❌ Duplicated code
- ❌ Inconsistent behavior risk
- ✅ Explicit per-strategy

**Decision**: Add to `BaseStrategyOptions` for consistency.

### 2. Field Types

```python
class BaseStrategyOptions(BaseModel):
    columns: Optional[Union[List[str], str]] = None
    exclude_columns: Optional[Union[List[str], str]] = None
```

- `columns`: List of column names or regex patterns to INCLUDE
- `exclude_columns`: List of column names or regex patterns to EXCLUDE
- Both accept:
  - List of strings: `["col1", "col2", "^score_.*"]`
  - Single string: `"^score_.*"` (convenience for single pattern)
- Regex patterns detected by presence of regex metacharacters: `^`, `$`, `.*`, `[`, `]`, etc.

### 3. Filter Application Logic

Order of operations:
1. Get all available columns from dataframe
2. Apply `columns` filter (if specified) → keep only matching columns
3. Apply `exclude_columns` filter (if specified) → remove matching columns
4. Return filtered column list

This allows: "Include all score columns except score_deprecated"
```yaml
columns: "^score_.*"
exclude_columns: "score_deprecated"
```

### 4. Regex Pattern Detection

```python
def _is_regex_pattern(pattern: str) -> bool:
    """Detect if a string is a regex pattern."""
    regex_indicators = ['^', '$', '.*', '[', ']', '(', ')', '|', '+', '?', '{', '}']
    return any(indicator in pattern for indicator in regex_indicators)
```

---

## Implementation Plan

### Phase 1: Config Model Updates (Task 4.2.1, 4.2.2)

**File**: `src/quivra/config.py`

Add to `BaseStrategyOptions`:
```python
class BaseStrategyOptions(BaseModel):
    columns: Optional[Union[List[str], str]] = Field(
        default=None,
        description="Column names or regex patterns to include. If not specified, all columns are included."
    )
    exclude_columns: Optional[Union[List[str], str]] = Field(
        default=None,
        description="Column names or regex patterns to exclude. Applied after 'columns' filter."
    )
    
    @field_validator('columns', 'exclude_columns')
    @classmethod
    def _normalize_to_list(cls, v):
        """Convert single string to list for consistent processing."""
        if v is None:
            return None
        if isinstance(v, str):
            return [v]
        return v
```

### Phase 2: Filtering Utility Functions (Task 4.2.3)

**File**: `src/quivra/views/strategies.py`

Add helper functions to `ViewStrategy` base class:

```python
def _is_regex_pattern(self, pattern: str) -> bool:
    """Detect if string is regex pattern."""
    regex_indicators = ['^', '$', '.*', '[', ']', '(', ')', '|', '+', '?', '{', '}']
    return any(indicator in pattern for indicator in regex_indicators)

def _matches_pattern(self, column_name: str, pattern: str) -> bool:
    """Check if column name matches pattern (exact or regex)."""
    if self._is_regex_pattern(pattern):
        try:
            return re.match(pattern, column_name) is not None
        except re.error as e:
            logger.warning(f"Invalid regex pattern '{pattern}': {e}")
            return False
    else:
        return column_name == pattern

def _apply_column_filters(
    self,
    available_columns: List[str],
    columns: Optional[List[str]],
    exclude_columns: Optional[List[str]],
) -> List[str]:
    """Apply include/exclude filters to column list."""
    # Start with all columns
    result = list(available_columns)
    
    # Apply include filter
    if columns:
        included = []
        for col in result:
            if any(self._matches_pattern(col, pattern) for pattern in columns):
                included.append(col)
        result = included
    
    # Apply exclude filter
    if exclude_columns:
        result = [
            col for col in result
            if not any(self._matches_pattern(col, pattern) for pattern in exclude_columns)
        ]
    
    return result
```

### Phase 3: Integrate Filtering into Strategies (Task 4.2.3)

Update each strategy's `generate_slices` method to use filtered columns:

**ColumnGlobalStrategy**:
```python
def generate_slices(self, dataframe, task_config, validated_options):
    available_cols = dataframe.collect_schema().names()
    filtered_cols = self._apply_column_filters(
        available_cols,
        validated_options.columns,
        validated_options.exclude_columns
    )
    df_filtered = dataframe.select(filtered_cols)
    # ... rest of logic
```

**SliceColumnIterativeStrategy**:
- Apply filters AFTER resolving column_range
- Filter only affects which columns in the range are processed

**GroupedColumnIterativeStrategy**:
- Apply filters to columns being iterated
- Don't filter id_col or order_col (they're structural)

**SliceAggregateStrategy**:
- Apply filters to columns in aggregate slice

**PredictorTargetCorrelationStrategy**:
- May apply to predictor_cols (need to decide)
- Probably don't apply filters here as columns are explicitly specified

### Phase 4: Testing (Tasks 4.2.4, 4.2.5)

**File**: `tests/unit/test_column_filtering.py`

Test cases:
1. **Basic inclusion**: `columns: ["col1", "col2"]`
2. **Regex inclusion**: `columns: "^score_.*"`
3. **Basic exclusion**: `exclude_columns: ["deprecated"]`
4. **Regex exclusion**: `exclude_columns: "^temp_.*"`
5. **Combined filters**: Include scores, exclude one
6. **Empty result**: Filters exclude all columns
7. **Invalid regex**: Graceful handling
8. **No filters specified**: All columns included
9. **Strategy-specific**: Test with ColumnGlobal and SliceColumnIterative
10. **YAML configuration**: Test loading from config file

---

## Edge Cases

1. **All columns filtered out**: 
   - Log warning, proceed with empty column list
   - Metrics will return no results (expected)

2. **Invalid regex patterns**:
   - Log warning with pattern and error
   - Skip that pattern (treat as non-match)

3. **Structural columns filtered**:
   - For GroupedColumnIterative: id_col, order_col should NOT be filterable
   - Add check: "Cannot filter structural columns"

4. **Filters conflict with strategy options**:
   - SliceColumnIterative has column_range
   - Apply filters AFTER range resolution
   - column_range defines search space, filters refine it

5. **Empty columns/exclude_columns list**:
   - Treat as None (no filtering)

---

## YAML Examples

```yaml
# Example 1: Include only score columns
analysis_tasks:
  - name: score_quality
    dataset: model_outputs
    view: columns  # alias for slice_column_iterative
    strategy_options:
      columns: "^score_.*"
      column_range: "score_a,score_z"
    default_metrics:
      - column_mean
      - column_null_percentage

# Example 2: Exclude temporary columns
analysis_tasks:
  - name: production_metrics
    dataset: results
    view: column_global
    strategy_options:
      exclude_columns: ["temp_", "debug_", "^test_.*"]
    default_metrics:
      - column_mean

# Example 3: Include specific columns by name
analysis_tasks:
  - name: key_metrics
    dataset: data
    view: columns
    strategy_options:
      columns: ["accuracy", "precision", "recall", "f1_score"]
      column_range: "accuracy,f1_score"
    default_metrics:
      - column_mean
```

---

## Backward Compatibility

- `columns` and `exclude_columns` are optional (default None)
- Existing configs without these fields work unchanged
- All existing tests should pass without modification

---

## Testing Strategy

1. **Unit tests**: `test_column_filtering.py`
   - Test filter logic in isolation
   - Test regex pattern detection
   - Test filter application
   - Test edge cases

2. **Integration tests**: Update existing strategy tests
   - Add column filtering to test_view_strategies.py
   - Verify filters work with actual strategies

3. **E2E tests**: Add to test_cli_basic_flow.py
   - Test YAML config with column filters
   - Verify metrics only run on filtered columns

---

## Success Criteria

- [ ] BaseStrategyOptions has columns and exclude_columns fields
- [ ] Validator normalizes single string to list
- [ ] ViewStrategy has _apply_column_filters method
- [ ] Regex pattern detection works correctly
- [ ] All view strategies apply column filters
- [ ] 15+ tests in test_column_filtering.py covering all cases
- [ ] All existing tests pass (347+)
- [ ] YAML examples documented
- [ ] Backward compatibility maintained

---

## Files to Modify

1. `src/quivra/config.py` - Add fields to BaseStrategyOptions
2. `src/quivra/views/strategies.py` - Add filtering methods to ViewStrategy
3. `src/quivra/views/strategies.py` - Update each strategy's generate_slices
4. `tests/unit/test_column_filtering.py` - NEW: Comprehensive test suite
5. `tests/unit/test_view_strategies.py` - Add tests for filtered strategies
6. `docs/PLAN_column_filtering.md` - This planning document

---

## Risks & Mitigation

**Risk**: Filters break existing functionality
- **Mitigation**: Optional fields, extensive testing, backward compatibility validation

**Risk**: Complex regex patterns cause performance issues
- **Mitigation**: Compile regex patterns once, cache if needed

**Risk**: Users confused about filter order (include vs exclude)
- **Mitigation**: Clear documentation with examples, error messages with guidance

**Risk**: Filtering structural columns breaks strategies
- **Mitigation**: Explicit checks for id_col, order_col in grouped strategy

---

## Future Enhancements

- [ ] Column type filters: "Include all numeric columns"
- [ ] Column filters at dataset level (in addition to strategy level)
- [ ] Filter caching for performance with large column sets
- [ ] Filter validation at config load time (warn if no columns match)
- [ ] Support for negative lookahead regex patterns

---

## Implementation Order

1. ✅ Create this planning document
2. Add fields to BaseStrategyOptions (config.py)
3. Add filtering utility methods to ViewStrategy base class
4. Update ColumnGlobalStrategy to apply filters
5. Update other strategies (SliceColumnIterative, Grouped, Aggregate)
6. Create comprehensive test suite
7. Run full test suite, verify 347+ passing
8. Update documentation examples
9. Commit and update tracker
