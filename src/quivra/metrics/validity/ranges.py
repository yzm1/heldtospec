from typing import Union

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check percentage of values within an inclusive numeric range",
    parameters={
        "min": {
            "type": float,
            "required": True,
            "description": "Inclusive minimum bound",
        },
        "max": {
            "type": float,
            "required": True,
            "description": "Inclusive maximum bound",
        },
    },
)
def range_check(df_slice: pl.LazyFrame, min: float, max: float) -> MetricResult:
    """Calculate percentage of non-null values within [min, max] inclusive."""

    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None)

    col_name = col_names[0]
    if col_name not in schema or not schema[col_name].is_numeric():
        logger.warning(
            f"Metric 'range_check' applied to non-numeric/missing column '{col_name}'."
        )
        return MetricResult(value=None)

    if min > max:
        raise ValueError(f"Invalid range: min ({min}) > max ({max})")

    stats = df_slice.select(
        [
            pl.col(col_name).is_not_null().sum().alias("non_null_count"),
            (
                pl.col(col_name)
                .is_not_null()
                .and_(pl.col(col_name) >= min)
                .and_(pl.col(col_name) <= max)
            )
            .sum()
            .alias("in_range_count"),
        ]
    ).collect()

    non_null_count = stats.item(0, "non_null_count")
    in_range_count = stats.item(0, "in_range_count")

    if non_null_count == 0:
        return MetricResult(value=100.0)

    return MetricResult(value=(in_range_count / non_null_count) * 100.0)


@register
class ValueRange:
    """Checks if values in a column are within a specified range [min_value, max_value].

    Returns the count of values that fall OUTSIDE the specified range.
    Supports numeric and temporal columns.
    """

    name = "value_range"

    def __call__(
        self,
        df: pl.LazyFrame,
        min_value: int | float | str | None = None,
        max_value: int | float | str | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Build the filter condition for INVALID values
            condition = None

            if min_value is not None:
                # If value < min_value, it's invalid
                min_cond = pl.col(col_name) < min_value
                condition = min_cond

            if max_value is not None:
                # If value > max_value, it's invalid
                max_cond = pl.col(col_name) > max_value
                condition = (
                    (condition | max_cond) if condition is not None else max_cond
                )

            if condition is None:
                # No range specified, so 0 invalid values
                return MetricResult(value=0)

            # Count rows where condition is true
            invalid_count = df.filter(condition).select(pl.len()).collect().item()
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description="Check percentage of values respecting decimal precision limit",
    parameters={
        "decimals": {
            "type": int,
            "required": False,
            "default": 2,
            "description": "Maximum number of decimal places allowed",
        }
    },
)
def numeric_precision(df: pl.LazyFrame, decimals: int = 2) -> MetricResult:
    """Check percentage of values respecting decimal precision limit.

    Args:
        df: LazyFrame containing a single column.
        decimals: Maximum number of decimal places allowed.

    Returns:
        Percentage of values with at most `decimals` decimal places.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

    col_name = col_names[0]
    col_type = schema[col_name]

    if not col_type.is_numeric():
        logger.warning(
            f"numeric_precision: applied to non-numeric column '{col_name}'. Returning None."
        )
        return MetricResult(value=None)

    stats = df.select(
        [
            pl.col(col_name).is_not_null().sum().alias("total_count"),
            pl.col(col_name)
            .filter(
                pl.col(col_name).is_not_null()
                & (pl.col(col_name) == pl.col(col_name).round(decimals))
            )
            .count()
            .alias("valid_count"),
        ]
    ).collect()

    total_count = stats.item(0, "total_count")
    valid_count = stats.item(0, "valid_count")

    if total_count == 0:
        return MetricResult(value=100.0)

    return MetricResult(value=(valid_count / total_count) * 100.0)


@register(
    description="Check if column values are monotonically increasing or decreasing",
    parameters={
        "direction": {
            "type": str,
            "required": False,
            "default": "increasing",
            "description": "Direction of monotonicity: 'increasing' or 'decreasing'",
        },
        "strict": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, values must be strictly increasing/decreasing (no duplicates).",
        },
    },
)
def monotonic_check(
    df: pl.LazyFrame, direction: str = "increasing", strict: bool = True
) -> MetricResult:
    """Check if column values are monotonically increasing or decreasing.

    Returns the count of rows that violate the monotonicity constraint.
    The first row is always considered valid (diff is null).
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in DataFrame")

    col_name = col_names[0]

    try:
        # Calculate diff
        # We need to ensure order is preserved. Polars LazyFrame doesn't guarantee order unless sorted?
        # But usually we assume input order is meaningful for monotonic check.
        # If the user wants to check if *sorted* data is monotonic, that's trivial (it is).
        # So we assume the physical order matters.

        # Note: Polars `diff` works on the physical order.

        diff_expr = pl.col(col_name).diff()

        condition = None
        if direction == "increasing":
            # Violation: diff <= 0 if strict, else diff < 0
            condition = (diff_expr <= 0) if strict else (diff_expr < 0)
        elif direction == "decreasing":
            # Violation: diff >= 0 if strict, else diff > 0
            condition = (diff_expr >= 0) if strict else (diff_expr > 0)
        else:
            return MetricResult(value=None, error=f"Invalid direction: {direction}")

        # Filter where condition is true
        # Note: diff() returns null for first element. Comparison with null is null (false-y in filter usually, or null).
        # We want to ignore the first element (null diff).
        # Polars: (null <= 0) is null. filter(null) drops the row.
        # So we are good.

        invalid_count = df.filter(condition).select(pl.len()).collect().item()

        return MetricResult(value=invalid_count)

    except Exception as e:
        logger.error(f"Error calculating monotonic_check for {col_name}: {e}")
        return MetricResult(value=None, error=str(e))
