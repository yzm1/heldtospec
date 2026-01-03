# Task 2.8.1: Output Serialization Module for MetricResult

**Task ID**: 2.8.1  
**Description**: Create output serialization module for `MetricResult` → DataFrame  
**Dependencies**: 3.4.1 (MetricResult dataclass) ✅ completed  
**Complexity**: Medium  
**Priority**: Should  
**Owner**: A1

---

## Current State Analysis

### Existing Infrastructure

1. **MetricResult dataclass** (`src/quivra/metric_result.py`):
   - Has `to_output_row()` method that returns dict
   - Serializes details to JSON string
   - Already handles value, details, error fields

2. **Evaluator** (`src/quivra/evaluator.py`):
   - Returns list of dicts (`all_task_results`)
   - Each dict has: metric, column, value, analysis_task, plus metadata
   - Uses `_serialize_metric_value()` for complex types

3. **Output module** (`src/quivra/cli/output.py`):
   - Has `output_results()` function that takes DataFrame
   - Supports markdown, JSON, CSV, parquet formats
   - No direct MetricResult awareness

### Problem

Currently, the evaluator creates dict records directly and serializes values manually. Task 2.8.1 wants to:
1. Centralize the serialization logic
2. Make it MetricResult-aware
3. Provide clean DataFrame conversion

---

## Proposed Solution

### Add `results_to_dataframe()` Function

Create a new function in `src/quivra/cli/output.py`:

```python
def results_to_dataframe(results: list[dict[str, Any]]) -> pl.DataFrame:
    """Convert evaluator results to Polars DataFrame with proper serialization.
    
    Handles MetricResult objects and legacy dict results, serializing complex
    types (dict, list) to JSON strings for robust DataFrame creation.
    
    Args:
        results: List of result dicts from evaluator, may contain:
            - metric: str - metric name
            - column: str | None - column name if applicable
            - value: Any - metric value (can be MetricResult)
            - analysis_task: str - task name
            - other metadata fields
    
    Returns:
        DataFrame with columns: analysis_task, metric, column, value, details, error
        
    Examples:
        >>> results = [
        ...     {"metric": "row_count", "value": MetricResult(value=100, details={"foo": "bar"}), 
        ...      "analysis_task": "task1", "column": None}
        ... ]
        >>> df = results_to_dataframe(results)
        >>> df.columns
        ['analysis_task', 'metric', 'column', 'value', 'details']
    """
```

### Implementation Steps

1. **Import MetricResult**:
   ```python
   from ..metric_result import MetricResult
   ```

2. **Process each result row**:
   - Check if `value` is a `MetricResult` instance
   - If yes, call `value.to_output_row()` to get serialized dict
   - Merge with other fields (metric, column, analysis_task, etc.)
   - If no, use existing `_serialize_metric_value()` logic

3. **Create DataFrame**:
   - Use `pl.DataFrame(processed_rows)`
   - Handle empty results gracefully

4. **Column ordering**:
   - Primary: analysis_task, metric, column, value
   - Optional: details, error
   - Metadata: other fields

### Key Decisions

- **Location**: Add to `src/quivra/cli/output.py` near other output functions
- **Keep backward compat**: Support both MetricResult and legacy dict/scalar values
- **Reuse existing**: Leverage `_serialize_metric_value()` for non-MetricResult values
- **No evaluator changes**: Evaluator continues returning list[dict], serialization happens at output layer

---

## Testing Strategy

### Unit Tests (`tests/unit/test_output_serialization.py`)

1. **test_results_to_dataframe_with_metric_result**
   - Input: Result dict with MetricResult value
   - Assert: DataFrame has value, details, error columns properly populated

2. **test_results_to_dataframe_with_legacy_scalar**
   - Input: Result dict with raw scalar value (int/float)
   - Assert: DataFrame has value column with scalar

3. **test_results_to_dataframe_with_legacy_dict**
   - Input: Result dict with dict value
   - Assert: Dict serialized to JSON string

4. **test_results_to_dataframe_mixed_results**
   - Input: Mix of MetricResult and legacy values
   - Assert: All processed correctly

5. **test_results_to_dataframe_empty**
   - Input: Empty list
   - Assert: Returns empty DataFrame

6. **test_results_to_dataframe_column_order**
   - Input: Multiple results
   - Assert: Columns in correct order (analysis_task first, value/details present)

7. **test_results_to_dataframe_with_metadata**
   - Input: Results with additional metadata fields (slice_id, target_column, etc.)
   - Assert: Metadata preserved in DataFrame

### Integration Test

- Update existing evaluator tests to use new function
- Verify full pipeline: evaluator → results_to_dataframe → output_results

---

## Impact Assessment

### Files to Modify

1. **src/quivra/cli/output.py** (primary implementation)
   - Add `results_to_dataframe()` function
   - Import `MetricResult`

2. **tests/unit/test_output_serialization.py** (new file)
   - Comprehensive unit tests

3. **No evaluator changes needed** (maintains backward compat)

### Breaking Changes

None - this is additive functionality.

---

## Success Criteria

- [x] `results_to_dataframe()` function created in output.py
- [x] Handles MetricResult instances via `to_output_row()`
- [x] Handles legacy scalar and dict values
- [x] All unit tests pass
- [x] DataFrame has proper column ordering
- [x] Empty results handled gracefully
- [x] No regressions in existing tests

---

## Follow-up Tasks

After 2.8.1 is complete:
- **2.8.2**: Implement JSON serialization with details/metadata
- **2.8.3**: Implement CSV output with metric columns

These tasks will use the `results_to_dataframe()` function as a foundation.
