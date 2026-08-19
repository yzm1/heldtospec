# Metrics API Reference

Built-in and custom metrics for data quality validation.

## Metric Registration

::: quivra.registry.register
    options:
      show_source: true

## Statistical Metrics

::: quivra.metrics.stats
    options:
      show_source: false
      filters:
        - "!^_"

## Completeness Metrics

::: quivra.metrics.completeness
    options:
      show_source: false
      filters:
        - "!^_"

## Validity Checks

::: quivra.metrics.validity_checks
    options:
      show_source: false
      filters:
        - "!^_"

## String Checks

::: quivra.metrics.string_checks
    options:
      show_source: false
      filters:
        - "!^_"

## Temporal Metrics

::: quivra.metrics.temporal
    options:
      show_source: false
      filters:
        - "!^_"

## Cross-Table Metrics

::: quivra.metrics.cross_table
    options:
      show_source: false
      filters:
        - "!^_"

## Creating Custom Metrics

See [Custom Metrics Guide](../CUSTOM_METRICS.md) for detailed instructions.

```python
from quivra.registry import register
from quivra.evaluator import MetricResult
import polars as pl

@register(
    description="Count rows where column value is even",
    parameters={
        "threshold": {
            "type": int,
            "required": False,
            "default": 0,
            "description": "Minimum expected even count"
        }
    }
)
def even_count(df: pl.LazyFrame, threshold: int = 0) -> MetricResult:
    \"\"\"Count even numbers in a column.
    
    Args:
        df: LazyFrame with one numeric column.
        threshold: Minimum expected count.
    
    Returns:
        MetricResult with even count.
    \"\"\"
    col_name = df.collect_schema().names()[0]
    count = df.filter(pl.col(col_name) % 2 == 0).select(pl.len()).collect().item()
    return MetricResult(value=count, details={"threshold": threshold})
```

## See Also

- [Metrics Reference](../METRICS.md) - Complete metrics list with examples
- [Custom Metrics](../CUSTOM_METRICS.md) - How to create custom metrics
