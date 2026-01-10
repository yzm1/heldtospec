import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check percentage of values with type mismatch (e.g., numeric strings)"
)
def type_mismatch_check(df_slice: pl.LazyFrame) -> MetricResult:
    """Detect type mismatches in a column.

    For String columns: returns percentage of values that look numeric.
    For numeric columns: returns 0.0 (no mismatch detected).
    For other types: returns None.

    Args:
        df_slice: LazyFrame containing a single column.

    Returns:
        Percentage of mismatched types (0-100), or None if not applicable.
    """
    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None)

    col_name = col_names[0]
    col_type = schema[col_name]

    # String columns: check for numeric-looking strings
    if col_type == pl.String:
        data = df_slice.select(col_name).collect()
        values = data[col_name].to_list()
        non_null = [v for v in values if v is not None]

        if not non_null:
            return MetricResult(value=0.0)

        numeric_looking = 0
        for v in non_null:
            try:
                float(str(v).strip())
                numeric_looking += 1
            except (ValueError, AttributeError):
                pass

        return MetricResult(value=(numeric_looking / len(non_null)) * 100.0)

    # Numeric columns: no mismatch detection (return 0)
    elif col_type.is_numeric():
        return MetricResult(value=0.0)

    # Other types: not applicable
    else:
        return MetricResult(value=None)
