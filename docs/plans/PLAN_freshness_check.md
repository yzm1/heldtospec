# Planning Document: freshness_check Metric (Task 19.10.4)

**Task**: Implement `freshness_check` metric for data staleness detection  
**Owner**: A3  
**Date**: 2026-01-10  
**Complexity**: Medium  
**Priority**: Should

---

## Objective

Implement a `freshness_check` metric that detects data staleness by comparing the most recent timestamp in a dataset against a threshold (current time or a reference timestamp).

## Use Cases

1. **Real-time Data Pipelines**: Ensure data is being updated frequently
2. **ETL Monitoring**: Detect when scheduled loads are delayed
3. **API Data**: Verify external data feeds are current
4. **SLA Compliance**: Alert when data exceeds maximum age

## Design

### Metric Signature

```python
@register(
    description="Check data freshness by comparing max timestamp to threshold",
    parameters={
        "max_age_hours": {
            "type": float,
            "required": False,
            "default": 24.0,
            "description": "Maximum allowed age in hours",
        },
        "reference_time": {
            "type": str,
            "required": False,
            "default": None,
            "description": "Reference timestamp (ISO 8601). If None, uses current time",
        },
        "column": {
            "type": str,
            "required": False,
            "default": None,
            "description": "Specific column to check. If None, uses first temporal column",
        },
    },
)
def freshness_check(
    df: pl.LazyFrame,
    max_age_hours: float = 24.0,
    reference_time: str | None = None,
    column: str | None = None,
) -> MetricResult:
    """Check if data is fresh (recent enough).

    Calculates time since the most recent timestamp in the dataset.
    Fails if data is older than max_age_hours.

    Args:
        df: LazyFrame with temporal column(s)
        max_age_hours: Maximum allowed age in hours
        reference_time: Reference timestamp (ISO 8601). If None, uses datetime.now(UTC)
        column: Specific column name. If None, auto-detects first temporal column

    Returns:
        MetricResult with:
        - value: Hours since most recent timestamp
        - details: {
            "max_timestamp": ISO string,
            "reference_time": ISO string,
            "hours_old": float,
            "is_fresh": bool
        }
    """
```

### Return Value Structure

```python
MetricResult(
    value=12.5,  # Hours since most recent timestamp
    details={
        "max_timestamp": "2026-01-10T10:00:00Z",
        "reference_time": "2026-01-10T22:30:00Z",
        "hours_old": 12.5,
        "is_fresh": True,  # True if hours_old <= max_age_hours
        "column_used": "created_at",
    },
)
```

### Threshold Configuration

Users can set thresholds in YAML:

```yaml
validate:
  - name: check_data_freshness
    dataset: transactions
    scope: table
    checks: [freshness_check]
    parameters:
      freshness_check:
        max_age_hours: 2.0  # Alert if data is >2 hours old
    thresholds:
      freshness_check:
        max: 2.0  # Fail if >2 hours old
```

## Implementation Steps

1. **Column Detection**
   - If `column` parameter provided, use it
   - Otherwise, scan schema for first `Datetime` column
   - Raise error if no temporal columns found

2. **Reference Time Handling**
   - If `reference_time` provided, parse ISO 8601 string
   - Otherwise, use `datetime.now(timezone.utc)`
   - Ensure timezone-aware comparison

3. **Freshness Calculation**
   - Query: `df.select(pl.col(column).max()).collect()`
   - Calculate delta: `reference_time - max_timestamp`
   - Convert to hours: `delta.total_seconds() / 3600`

4. **Edge Cases**
   - Empty dataset → return `None` with error "No data"
   - All nulls in column → return `None` with error "All timestamps are null"
   - Future timestamps (max > reference) → return negative hours (document behavior)
   - Timezone-naive timestamps → treat as UTC (document assumption)

5. **Testing**
   - Fresh data (1 hour old, threshold 24h) → pass
   - Stale data (48 hours old, threshold 24h) → fail
   - Empty dataset → None
   - Future timestamps → negative hours

## Example Usage

### YAML Configuration

```yaml
validate:
  - name: monitor_transaction_freshness
    dataset: transactions
    scope: table
    checks: [freshness_check]
    parameters:
      freshness_check:
        max_age_hours: 1.0
        column: "transaction_time"
    thresholds:
      freshness_check:
        max: 1.0  # Fail if oldest transaction is >1 hour old
```

### Python API

```python
from quivra.metrics.temporal import freshness_check
import polars as pl
from datetime import datetime, timezone, timedelta

# Create test data
df = pl.DataFrame(
    {
        "timestamp": [
            datetime.now(timezone.utc) - timedelta(hours=0.5),
            datetime.now(timezone.utc) - timedelta(hours=12),
            datetime.now(timezone.utc) - timedelta(hours=36),
        ]
    }
).lazy()

result = freshness_check(df, max_age_hours=24.0)
print(f"Data is {result.value:.1f} hours old")
print(f"Fresh: {result.details['is_fresh']}")
```

## Error Handling

- **No temporal columns**: Return `MetricResult(value=None, error="No temporal columns found")`
- **Column not found**: Return `MetricResult(value=None, error=f"Column '{column}' not found")`
- **Invalid reference_time**: Return `MetricResult(value=None, error="Invalid ISO 8601 timestamp")`
- **Empty dataset**: Return `MetricResult(value=None, error="Dataset is empty")`
- **All nulls**: Return `MetricResult(value=None, error="All timestamps are null")`

## Testing Strategy

1. **Unit Tests** (`tests/metrics/test_temporal.py`)
   - Fresh data (pass)
   - Stale data (fail)
   - Empty dataset
   - All nulls
   - Custom reference_time
   - Future timestamps (edge case)
   - Multiple temporal columns (column selection)

2. **Integration Test** (`tests/integration/`)
   - Full pipeline with freshness check in YAML config
   - Verify threshold violations trigger failure

## Dependencies

- `datetime` (timezone handling)
- `polars` (LazyFrame operations)
- Existing: `MetricResult`, `register`, `logger`

## Risks & Mitigations

1. **Risk**: Timezone confusion (naive vs aware timestamps)
   - **Mitigation**: Always work in UTC, document assumption

2. **Risk**: Clock skew in distributed systems
   - **Mitigation**: Document that reference_time can be provided explicitly

3. **Risk**: Large datasets with expensive `.max()` operation
   - **Mitigation**: Polars optimizes aggregations, no materialization needed

## Acceptance Criteria

- [ ] `freshness_check` function implemented in `src/metrics/temporal.py`
- [ ] Registered with `@register` decorator
- [ ] Comprehensive docstring with examples
- [ ] Unit tests pass (at least 5 test cases)
- [ ] Integration test with YAML config
- [ ] Documentation updated in `docs/METRICS.md`
- [ ] Task 19.10.4 marked completed

## Timeline

- Planning: 10 minutes (complete)
- Implementation: 30 minutes
- Testing: 20 minutes
- Documentation: 10 minutes
- **Total**: ~70 minutes

---

**Status**: Planning complete, ready for implementation.
