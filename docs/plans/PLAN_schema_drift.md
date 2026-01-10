# Planning Document: schema_drift Metric (Task 19.10.6)

**Task ID**: 19.10.6  
**Description**: Implement `schema_drift` metric (detect column changes)  
**Complexity**: Medium  
**Priority**: Should  
**Owner**: A3  

---

## Overview

The `schema_drift` metric detects changes in a dataset's schema by comparing the current schema against a reference (baseline) schema. This is critical for data pipelines where schema stability is expected, and unexpected changes can break downstream systems.

**Use Cases**:
- Detect when new columns are added to a dataset
- Detect when columns are removed from a dataset
- Detect when column types change (e.g., Int64 → Float64)
- Monitor data pipeline stability
- Prevent breaking changes from propagating downstream

---

## Design Decisions

### 1. Comparison Approach

**Option A: Compare against stored reference schema**
- User provides `reference_schema` as a parameter (dict mapping column names to types)
- Similar to existing `schema_match` metric
- Pros: Explicit, testable, no external dependencies
- Cons: Requires manual schema definition

**Option B: Load reference schema from file**
- User provides path to JSON/YAML file with schema
- Pros: Schema can be versioned, shared across configs
- Cons: File I/O complexity, error handling

**Option C: Compare against previous run (stateful)**
- Store schema from previous run in metadata store
- Pros: Automatic drift detection without manual schema definition
- Cons: Requires persistence layer, complex

**Decision**: **Option A** for v1 (simplest, most reliable). Future enhancement can add Option B for convenience.

### 2. What to Detect

The metric will detect:
1. **Added columns**: Columns in current schema but not in reference
2. **Removed columns**: Columns in reference schema but not in current
3. **Type changes**: Column exists in both but type differs
4. **Column reordering**: (Optional - may be noisy, exclude for v1)

### 3. Return Value

**Approach**: Return a **drift score** where 0.0 = no drift, 1.0 = complete drift

**Calculation**:
```
drift_score = (added_count + removed_count + changed_count) / max(reference_cols, current_cols)
```

This gives a normalized score between 0.0 and 1.0, where:
- 0.0 = perfect match
- 0.1 = 10% of columns changed
- 1.0 = all columns changed

**Alternative**: Return boolean (0/1) for "has drift". This is simpler but less informative.

**Decision**: Use **drift score** for better granularity. Users can set thresholds like `max: 0.1` to allow up to 10% drift.

### 4. Metadata Details

Include detailed drift information in `details` field:
```python
{
    "added_columns": ["new_col1", "new_col2"],
    "removed_columns": ["old_col"],
    "type_changes": [
        {"column": "amount", "expected": "Int64", "actual": "Float64"}
    ],
    "reference_column_count": 10,
    "current_column_count": 11,
    "drift_score": 0.27  # (2 added + 1 removed + 1 changed) / 11
}
```

---

## Implementation Plan

### Function Signature

```python
@register
def schema_drift(
    df: pl.LazyFrame,
    reference_schema: dict[str, str]
) -> MetricResult:
    """
    Detect schema drift by comparing current schema to a reference schema.
    
    Parameters:
        df: The DataFrame to check
        reference_schema: Dict mapping column names to expected type strings
                         Example: {"col1": "Int64", "col2": "Utf8"}
    
    Returns:
        MetricResult with:
        - value: Drift score (0.0 = no drift, 1.0 = complete drift)
        - details: Added/removed/changed columns with types
    """
```

### Algorithm

1. **Normalize type strings**: Convert both reference and actual types to lowercase, handle common aliases (string→utf8, int→int64, etc.)
2. **Collect current schema**: Use `df.collect_schema()` (lightweight, no data collection)
3. **Identify added columns**: `current_cols - reference_cols`
4. **Identify removed columns**: `reference_cols - current_cols`
5. **Identify type changes**: For columns in both, compare normalized type strings
6. **Calculate drift score**: `(added + removed + changed) / max(len(reference), len(current))`
7. **Return MetricResult** with score and detailed breakdown

### Edge Cases

1. **Empty reference schema**: Should error or return high drift score?
   - **Decision**: Raise `ValueError` - reference schema is required
2. **Empty current schema**: Should return drift score of 1.0 (all columns removed)
3. **Identical schemas**: Return 0.0 (no drift)
4. **Reference has 1 column, current has 100**: Drift score approaches 1.0 but capped
5. **Type normalization**: Handle case sensitivity, common aliases
   - Use similar logic to `schema_match` metric

### Type Normalization

Reuse the normalization logic from `schema_match`:
```python
def normalize_type(type_str: str) -> str:
    """Normalize type string for comparison."""
    normalized = type_str.lower()
    
    # Handle common aliases
    aliases = {
        "string": "utf8",
        "int": "int64",
        "float": "float64",
        "bool": "boolean"
    }
    
    return aliases.get(normalized, normalized)
```

---

## Testing Strategy

### Test Cases

1. **No drift**: Reference matches current exactly → score = 0.0
2. **Added columns**: Current has 2 extra columns → score = 2/12 = 0.167
3. **Removed columns**: Current missing 1 column → score = 1/10 = 0.1
4. **Type changes**: 1 column type changed → score = 1/10 = 0.1
5. **Multiple changes**: 1 added, 1 removed, 1 changed → score = 3/11 = 0.27
6. **Complete drift**: All columns different → score = 1.0
7. **Empty current schema**: All columns removed → score = 1.0
8. **Case sensitivity**: "Int64" vs "int64" should be treated as same
9. **Type aliases**: "string" should match "Utf8"
10. **Error case**: Empty reference schema raises ValueError

### Test Structure

```python
def test_schema_drift_no_change():
    """Test that identical schemas return 0.0 drift."""
    
def test_schema_drift_added_columns():
    """Test detection of newly added columns."""
    
def test_schema_drift_removed_columns():
    """Test detection of removed columns."""
    
def test_schema_drift_type_changes():
    """Test detection of column type changes."""
    
def test_schema_drift_multiple_changes():
    """Test combination of added, removed, and changed columns."""
    
def test_schema_drift_complete_change():
    """Test completely different schemas."""
    
def test_schema_drift_empty_current():
    """Test handling of empty current schema (all columns removed)."""
    
def test_schema_drift_type_normalization():
    """Test that type aliases are handled correctly."""
    
def test_schema_drift_case_insensitive():
    """Test that type comparison is case-insensitive."""
    
def test_schema_drift_empty_reference():
    """Test that empty reference schema raises error."""
```

---

## Integration Points

### 1. Config YAML Example

```yaml
sources:
  - name: sales_data
    path: data/sales.csv

tasks:
  - name: Monitor Schema Stability
    source: sales_data
    scope: table
    metrics:
      - name: schema_drift
        reference_schema:
          order_id: Int64
          customer_id: Int64
          product: Utf8
          quantity: Int64
          price: Float64
          order_date: Date
    thresholds:
      - metric: schema_drift
        max: 0.1  # Allow up to 10% drift (e.g., 1 column out of 10)
```

### 2. JSON Schema Update

Add to `docs/quivra-config-schema.json`:
```json
{
  "name": "schema_drift",
  "description": "Detect schema drift by comparing current schema to reference",
  "parameters": {
    "reference_schema": {
      "type": "object",
      "description": "Mapping of column names to expected type strings",
      "additionalProperties": {
        "type": "string"
      }
    }
  }
}
```

### 3. Documentation

Update `docs/METRICS.md` to include:
- Description of schema_drift metric
- Use cases and examples
- Interpretation of drift score
- Threshold recommendations

---

## Implementation Steps

1. ✓ Create planning document (this file)
2. Implement `schema_drift` function in `src/metrics/schema_checks.py`
3. Add helper function for type normalization (or reuse from `schema_match`)
4. Write 10 comprehensive test cases in `tests/metrics/test_schema_checks.py`
5. Run tests and fix any issues
6. Update `docs/METRICS.md` with schema_drift documentation
7. Add example to `examples/` directory
8. Commit and push changes
9. Mark task 19.10.6 as completed in TASK_TRACKER.md

---

## Success Criteria

- ✓ Function signature matches design
- ✓ All 10 test cases pass
- ✓ Drift score calculation is correct (0.0 to 1.0 range)
- ✓ Detailed metadata includes added/removed/changed columns
- ✓ Type normalization handles common aliases
- ✓ Error handling for invalid inputs
- ✓ Integration with existing metrics system (uses `@register`)
- ✓ Example config demonstrates real-world usage

---

## Future Enhancements

1. **Load reference schema from file**: Accept `reference_schema_path` parameter
2. **Schema versioning**: Track schema changes over time
3. **Stateful drift detection**: Compare against previous run automatically
4. **Column reordering detection**: Optionally flag when column order changes
5. **Nullable changes**: Detect when column nullability changes
6. **Constraint drift**: Detect changes in column constraints (unique, primary key, etc.)
7. **Semantic drift**: Use LLMs to detect semantic changes (e.g., "customer_id" → "user_id")

---

## Related Tasks

- 19.10.1-19.10.4: Other new metrics (entropy, skewness, kurtosis, freshness_check)
- 19.13.1: JSON Schema for YAML config (already completed)
- 16.7: Schema inference (can generate reference schemas automatically)

---

## References

- Existing `schema_match` metric in `src/metrics/schema_checks.py`
- Polars schema API: `df.collect_schema()`, `schema.names()`, `schema[col]`
- ADR 0018: Schema Inference (mentions schema drift detection)
- PLAN_schema_inference.md: Future work on schema inference

---

## Notes

- **Reuse existing code**: The type normalization logic from `schema_match` can be extracted into a helper function
- **Performance**: `collect_schema()` is lightweight (no data collection), so this metric is fast
- **Backwards compatibility**: This metric is additive (new functionality), no breaking changes
- **User experience**: Clear error messages for invalid reference schemas, detailed drift breakdown in metadata

---

## Estimated Effort

- Implementation: 30-45 minutes
- Testing: 30-45 minutes
- Documentation: 15-20 minutes
- Total: ~1.5-2 hours

---

*Planning document created by A3 on 2025-01-27*
