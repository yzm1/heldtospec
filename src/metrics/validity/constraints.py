import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import MetricCategory, register


@register(
    description="Check uniqueness of specified key columns (primary key constraint)",
    parameters={
        "columns": {
            "type": list,
            "required": True,
            "description": "List of column names forming the key",
        }
    },
)
def unique_key_check(df: pl.LazyFrame, columns: list) -> MetricResult:
    """Check percentage of rows with unique key combinations.

    Args:
        df: LazyFrame with multiple columns.
        columns: List of column names forming the key.

    Returns:
        Percentage of unique key combinations (100.0 = perfect uniqueness).

    Raises:
        ValueError: if columns list is empty.
    """
    if not columns:
        raise ValueError("unique_key_check: 'columns' parameter cannot be empty")

    schema = df.collect_schema()
    schema_names = schema.names()

    # Check all columns exist
    missing = [col for col in columns if col not in schema_names]
    if missing:
        logger.warning(
            f"unique_key_check: columns {missing} not found in schema. Returning None."
        )
        return MetricResult(value=None)

    # Collect and drop nulls in key columns
    data = df.select(columns).collect()
    non_null_key_data = data.drop_nulls(subset=columns)

    rows_with_keys = len(non_null_key_data)
    if rows_with_keys == 0:
        return MetricResult(value=100.0)

    unique_keys = non_null_key_data.unique(subset=columns).height

    return MetricResult(value=(unique_keys / rows_with_keys) * 100.0)


@register(
    category=MetricCategory.VALIDITY,
    description="Evaluates a Polars expression on the DataFrame.",
    parameters={
        "expression": {
            "type": str,
            "required": True,
            "description": "Polars expression string",
        },
        "mode": {
            "type": str,
            "required": False,
            "default": "auto",
            "description": "Evaluation mode: 'boolean', 'scalar', or 'auto'",
        },
    },
)
def expr_check(df: pl.LazyFrame, expression: str, mode: str = "auto") -> MetricResult:
    """
    Evaluates a Polars expression.

    Modes:
    - 'boolean': Expects expression to return a boolean column. Metric value is % of True.
    - 'scalar': Expects expression to return a single scalar value (e.g. aggregation).
    - 'auto': Infers mode based on expression result.
    """
    try:
        expr = pl.sql_expr(expression)
    except Exception as e:
        return MetricResult(value=None, error=f"Invalid expression syntax: {e}")

    try:
        if mode == "boolean":
            # Calculate percentage of True
            stats = df.select(
                [
                    expr.sum().alias("passed"),
                    pl.count().alias("total"),
                ]
            ).collect()

            passed = stats["passed"][0]
            total = stats["total"][0]

            if total == 0:
                return MetricResult(value=100.0)

            # Handle case where passed is None (e.g. all nulls?)
            if passed is None:
                passed = 0

            value = (passed / total) * 100.0
            return MetricResult(value=value, details={"passed": passed, "total": total})

        elif mode == "scalar":
            res = df.select(expr).collect()
            if res.is_empty():
                return MetricResult(
                    value=None, error="Expression returned empty result"
                )
            val = res.item(0, 0)
            return MetricResult(value=val)

        else:  # auto
            # Heuristic: Check if it returns a scalar or column
            # We use limit(2) to check if it aggregates
            preview = df.select(expr).limit(2).collect()

            if preview.height == 0:
                # Empty DF, can't determine.
                return MetricResult(
                    value=None, error="Empty DataFrame, cannot infer mode"
                )

            # is_scalar check removed (unused)

            # Wait, checking df length is expensive.
            # If preview.height == 1, it COULD be a scalar aggregation OR a column on a 1-row DF.
            # If it's a 1-row DF, scalar and boolean logic are similar (100% or 0% or value).

            # Let's check the type
            dtype = preview.dtypes[0]

            if dtype == pl.Boolean:
                # Assume boolean check unless explicitly scalar?
                # Even if it's a scalar boolean (e.g. "AVG(a) > 5"), it returns 1 row.
                # If it returns 1 row of boolean, we can treat it as scalar (1.0 or 0.0) or boolean (100% or 0%).
                # Let's treat boolean type as boolean check (percentage).
                return expr_check(df, expression, mode="boolean")
            elif preview.height == 1:
                # Likely scalar aggregation (if DF > 1 row)
                # We'll treat as scalar
                return expr_check(df, expression, mode="scalar")
            else:
                # Multiple rows, non-boolean.
                return MetricResult(
                    value=None,
                    error=f"Expression returned non-boolean column of type {dtype}. Use mode='scalar' for aggregations.",
                )

    except Exception as e:
        logger.error(f"Error in expr_check: {e}")
        return MetricResult(value=None, error=str(e))
