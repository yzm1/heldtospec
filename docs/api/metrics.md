# Metrics API reference

Built-in and custom metrics for data quality validation.

## Metric registration

::: heldtospec.registry.register
    options:
      show_source: true

## Statistical metrics

::: heldtospec.metrics.stats
    options:
      show_source: false
      filters:
        - "!^_"

## Completeness metrics

::: heldtospec.metrics.completeness
    options:
      show_source: false
      filters:
        - "!^_"

## Validity checks

::: heldtospec.metrics.validity_checks
    options:
      show_source: false
      filters:
        - "!^_"

## String checks

::: heldtospec.metrics.string_checks
    options:
      show_source: false
      filters:
        - "!^_"

## Temporal metrics

::: heldtospec.metrics.temporal
    options:
      show_source: false
      filters:
        - "!^_"

## Cross-table metrics

::: heldtospec.metrics.cross_table
    options:
      show_source: false
      filters:
        - "!^_"

## Creating custom metrics

See [Custom Metrics Guide](../CUSTOM_METRICS.md) for detailed instructions.

```python
import polars as pl

from heldtospec import MetricResult, register


@register(
    description="Count rows where column value is even",
)
def even_count(df: pl.LazyFrame) -> MetricResult:
    """Count even numbers in a column.

    Args:
        df: LazyFrame with one numeric column.
    Returns:
        MetricResult with even count.
    """
    col_name = df.collect_schema().names()[0]
    count = df.filter(pl.col(col_name) % 2 == 0).select(pl.len()).collect().item()
    return MetricResult(value=count)
```

## See also

- [Metrics Reference](../METRICS.md) - Complete metrics list with examples
- [Custom Metrics](../CUSTOM_METRICS.md) - How to create custom metrics
