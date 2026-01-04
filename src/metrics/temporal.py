from datetime import time

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check percentage of timestamps falling within business hours",
    parameters={
        "start_hour": {
            "type": int,
            "required": False,
            "default": 9,
            "description": "Start hour of business day (0-23)",
        },
        "end_hour": {
            "type": int,
            "required": False,
            "default": 17,
            "description": "End hour of business day (0-23)",
        },
        "weekdays_only": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, also checks that day is Mon-Fri",
        },
    },
)
def business_hours_check(
    df: pl.LazyFrame,
    start_hour: int = 9,
    end_hour: int = 17,
    weekdays_only: bool = True,
) -> MetricResult:
    """Check percentage of timestamps falling within business hours.

    Args:
        df: LazyFrame containing a single temporal column.
        start_hour: Start hour (inclusive).
        end_hour: End hour (exclusive).
        weekdays_only: If True, exclude weekends (Sat, Sun).

    Returns:
        Percentage of timestamps within business hours.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

    col_name = col_names[0]
    col_type = schema[col_name]

    # Check if column is temporal
    if not (col_type == pl.Datetime or col_type == pl.Date or col_type == pl.Time):
        # Try to see if it can be treated as temporal, but for now strict check
        # Actually pl.Date doesn't have hours, so we should probably restrict to Datetime/Time
        pass

    if col_type == pl.Date:
        logger.warning(
            f"business_hours_check: applied to Date column '{col_name}'. Time component missing."
        )
        return MetricResult(
            value=None, error="Cannot check business hours on Date column"
        )

    if not (col_type == pl.Datetime or col_type == pl.Time):
        logger.warning(
            f"business_hours_check: applied to non-temporal column '{col_name}' ({col_type}). Returning None."
        )
        return MetricResult(value=None)

    # Build condition
    # Hour check: start_hour <= hour < end_hour
    hour_expr = pl.col(col_name).dt.hour()
    condition = (hour_expr >= start_hour) & (hour_expr < end_hour)

    if weekdays_only and col_type == pl.Datetime:
        # Weekday check: Mon=1, Sun=7. Weekdays are 1-5.
        weekday_expr = pl.col(col_name).dt.weekday()
        condition = condition & (weekday_expr <= 5)
    elif weekdays_only and col_type == pl.Time:
        # Time column has no date, so cannot check weekday
        pass

    stats = df.select(
        [
            pl.col(col_name).is_not_null().sum().alias("total_count"),
            pl.col(col_name)
            .filter(pl.col(col_name).is_not_null() & condition)
            .count()
            .alias("valid_count"),
        ]
    ).collect()

    total_count = stats.item(0, "total_count")
    valid_count = stats.item(0, "valid_count")

    if total_count == 0:
        return MetricResult(value=100.0)

    return MetricResult(value=(valid_count / total_count) * 100.0)
