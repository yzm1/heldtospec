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


@register
class DuplicateTimestamps:
    """Counts duplicate timestamps in a column.

    Returns the count of rows that have a duplicate timestamp (excluding the first occurrence).
    """

    name = "duplicate_timestamps"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            total_rows = df.collect().height
            unique_rows = df.select(pl.col(col_name)).unique().collect().height

            duplicate_count = total_rows - unique_rows
            return MetricResult(value=duplicate_count)
        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register
class TimestampOrdering:
    """Checks if timestamp_a <= timestamp_b for all rows.

    Requires two columns in the input DataFrame.
    Returns the count of rows where timestamp_a > timestamp_b.
    """

    name = "timestamp_ordering"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if len(col_names) < 2:
            return MetricResult(
                value=None, error="TimestampOrdering requires at least 2 columns"
            )

        col_a = col_names[0]
        col_b = col_names[1]

        try:
            # Count rows where col_a > col_b
            invalid_count = df.filter(pl.col(col_a) > pl.col(col_b)).collect().height
            return MetricResult(value=invalid_count)
        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_a}, {col_b}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description="Detect gaps in time series data larger than a specified frequency",
    parameters={
        "frequency": {
            "type": str,
            "required": True,
            "description": "Expected frequency (e.g., '1h', '1d'). Gaps larger than this are counted.",
        }
    },
)
def gap_detection(df: pl.LazyFrame, frequency: str) -> MetricResult:
    """Detect gaps in time series data.

    Sorts the data by timestamp and calculates the difference between consecutive timestamps.
    Returns the count of intervals that are strictly larger than the specified frequency.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in DataFrame")

    col_name = col_names[0]

    # Check if temporal
    col_type = schema[col_name]
    if not (col_type == pl.Datetime or col_type == pl.Date):
        return MetricResult(value=None, error=f"Column {col_name} is not temporal")

    try:
        # Sort and calculate diff
        # We need to parse frequency to a duration string that Polars understands, or use it directly if valid.
        # Polars duration strings: "1h", "1d", etc.

        # We want to check if diff > frequency.
        # Polars doesn't support direct comparison of Duration with string in all versions,
        # but usually `pl.duration(hours=1)` etc. is needed.
        # Or we can cast string to duration?

        # Actually, `pl.col("ts").diff() > pl.duration(hours=1)` works if we construct the duration.
        # But parsing "1h" to `pl.duration` args is manual.

        # Alternative: Convert diff to total seconds/milliseconds and compare?
        # Or use `pl.col().diff().dt.total_seconds()`.

        # But `frequency` is a string like "1h".
        # Polars has `pl.duration` but it takes kwargs.

        # Let's try to use `str_to_duration` helper or just assume simple format?
        # Or maybe we can use `pl.lit(frequency).str.to_duration()`? No.

        # Let's assume the user passes a duration string that we can parse or use.
        # Actually, if we use `dt.truncate` or similar, we use these strings.

        # Let's try to parse simple strings: "1d", "1h", "30m", "10s".
        import re

        match = re.match(r"(\d+)([dhms])", frequency)
        if not match:
            return MetricResult(
                value=None,
                error=f"Invalid frequency format: {frequency}. Use '1d', '1h', '30m', '10s'.",
            )

        val = int(match.group(1))
        unit = match.group(2)

        duration_kwargs = {}
        if unit == "d":
            duration_kwargs["days"] = val
        elif unit == "h":
            duration_kwargs["hours"] = val
        elif unit == "m":
            duration_kwargs["minutes"] = val
        elif unit == "s":
            duration_kwargs["seconds"] = val

        threshold = pl.duration(**duration_kwargs)

        # Sort is expensive but necessary for gap detection
        sorted_df = df.sort(col_name)

        gap_count = (
            sorted_df.select((pl.col(col_name).diff() > threshold).sum())
            .collect()
            .item()
        )

        return MetricResult(value=gap_count)

    except Exception as e:
        logger.error(f"Error calculating gap_detection for {col_name}: {e}")
        return MetricResult(value=None, error=str(e))


@register(
    description="Detect gaps in integer sequences",
    parameters={
        "step": {
            "type": int,
            "required": False,
            "default": 1,
            "description": "Expected step size between sequence numbers",
        }
    },
)
def sequence_gaps(df: pl.LazyFrame, step: int = 1) -> MetricResult:
    """Detect gaps in integer sequences.

    Sorts the data and checks if the difference between consecutive values is equal to `step`.
    Returns the count of gaps (where diff > step).
    Note: Duplicate values (diff == 0) are NOT considered gaps in this metric (unless step=0?).
    If step=1, diff=0 is a duplicate, diff=2 is a gap.
    We count occurrences where diff > step.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in DataFrame")

    col_name = col_names[0]

    if not schema[col_name].is_numeric():
        return MetricResult(value=None, error=f"Column {col_name} is not numeric")

    try:
        sorted_df = df.sort(col_name)

        # diff > step implies a gap.
        # diff < step implies duplicate or disorder (but we sorted).
        # If diff == 0 and step == 1, it's a duplicate. Is that a sequence gap? No.
        # So we strictly look for diff > step.

        gap_count = (
            sorted_df.select((pl.col(col_name).diff() > step).sum()).collect().item()
        )

        return MetricResult(value=gap_count)

    except Exception as e:
        logger.error(f"Error calculating sequence_gaps for {col_name}: {e}")
        return MetricResult(value=None, error=str(e))
