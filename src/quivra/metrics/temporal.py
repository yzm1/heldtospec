import polars as pl

from quivra.capabilities import MetricInputMode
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
        # Was 100.0 - "all timestamps are within business hours" about a slice
        # with no timestamps, which passes a `min: 100` gate. The four metrics
        # in this file answered this three different ways: 100.0 here and in
        # `late_arriving_data`, 0 in `gap_detection`, None with an error in
        # `duplicate_timestamps`. None is the one that is not a claim.
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    col_type = schema[col_name]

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
    """Counts duplicate timestamps in a column. Lower is better (``max: 0``).

    Returns the number of rows carrying a timestamp that another row already
    had - the first occurrence of each value is not counted.

    **Nulls are excluded.** They were not, and Polars' `unique()` treats nulls
    as equal to each other, so a column of missing timestamps reported
    duplicates that do not exist::

        [None, None, t1]    -> 1 "duplicate"
        [None, None, None]  -> 2 "duplicates"

    A null is not a timestamp, so it cannot duplicate one;
    `column_null_percentage` is the metric for missing values. This is the same
    root cause as Finding 230 in `table_checks.py`, in a second file.
    """

    name = "duplicate_timestamps"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(
                value=None, error="No columns in slice - nothing to check."
            )

        col_name = col_names[0]

        try:
            # `drop_nulls` first: Polars' `unique()` counts all nulls as one
            # value, so N missing timestamps used to contribute N-1 phantom
            # duplicates.
            present = df.select(pl.col(col_name)).drop_nulls()
            total_rows = present.select(pl.len()).collect().item()
            unique_rows = present.unique().select(pl.len()).collect().item()

            duplicate_count = total_rows - unique_rows
            return MetricResult(
                value=duplicate_count,
                details={"non_null_count": total_rows, "distinct_count": unique_rows},
            )
        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description=(
        "Count of rows where the start timestamp is later than the end timestamp"
    ),
    input_mode=MetricInputMode.SLICE,
    parameters={
        "start_column": {
            "type": str,
            "required": False,
            "default": None,
            "description": (
                "Column expected to hold the earlier timestamp. Defaults to the "
                "first column in schema order, which depends on the source "
                "layout rather than on intent."
            ),
        },
        "end_column": {
            "type": str,
            "required": False,
            "default": None,
            "description": (
                "Column expected to hold the later timestamp. Defaults to the "
                "second column in schema order."
            ),
        },
    },
)
class TimestampOrdering:
    """Rows where the earlier timestamp is not actually earlier. ``max: 0``.

    Returns the count of rows where the start value is greater than the end
    value.

    `start_column` and `end_column` name the two columns. Without them the
    metric falls back to the first two columns **in schema order**, which is
    what it always did and has no way to be right: declaring the same data with
    the columns the other way round flips the answer::

        columns declared start, end   -> 0 violations
        SAME DATA declared end, start -> 1 violation

    Adding a column to the source, or a `select` that reorders, silently
    changes what is being compared. The metric registered no parameters at all,
    so naming them was not possible.
    """

    name = "timestamp_ordering"

    def __call__(
        self,
        df: pl.LazyFrame,
        start_column: str | None = None,
        end_column: str | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()

        if start_column or end_column:
            missing = [
                name
                for name in (start_column, end_column)
                if name is not None and name not in col_names
            ]
            if missing:
                return MetricResult(value=None, error=f"Columns not found: {missing}")
            if not (start_column and end_column):
                return MetricResult(
                    value=None,
                    error=(
                        "Name both start_column and end_column, or neither - "
                        "naming one leaves the other to schema order."
                    ),
                )
            col_a, col_b = start_column, end_column
        else:
            if len(col_names) < 2:
                return MetricResult(
                    value=None, error="TimestampOrdering requires at least 2 columns"
                )
            col_a = col_names[0]
            col_b = col_names[1]

        try:
            # Count rows where col_a > col_b
            invalid_count = (
                df.filter(pl.col(col_a) > pl.col(col_b))
                .select(pl.len())
                .collect()
                .item()
            )
            return MetricResult(value=invalid_count)
        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_a}, {col_b}: {e}")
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


@register(
    description="Find missing time intervals in a time series",
    parameters={
        "frequency": {
            "type": str,
            "required": True,
            "description": "Expected frequency (e.g. '1h', '1d', '15m')",
        },
        "tolerance": {
            "type": str,
            "required": False,
            "default": None,
            "description": "Optional tolerance for gap detection (e.g. '5m')",
        },
    },
)
def gap_detection(
    df: pl.LazyFrame, frequency: str, tolerance: str | None = None
) -> MetricResult:
    """Find missing time intervals in a time series.

    Sorts the data by timestamp and checks if the difference between consecutive
    timestamps exceeds the expected frequency (plus tolerance).

    Args:
        df: LazyFrame containing a single temporal column.
        frequency: Expected frequency string (e.g. '1h', '1d').
        tolerance: Optional tolerance string (e.g. '5m').

    Returns:
        Count of gaps found.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]
    col_type = schema[col_name]

    if not (col_type == pl.Datetime or col_type == pl.Date):
        return MetricResult(
            value=None, error=f"Column {col_name} is not a Datetime or Date"
        )

    try:
        # Parse frequency and tolerance to duration
        # Polars duration strings are like '1h', '1d'.
        # We can use pl.duration() but it takes kwargs.
        # Or we can just use the string in expressions if supported.
        # diff() returns duration.
        # We want to check if diff > frequency + tolerance.

        # We need to sort first
        sorted_df = df.sort(col_name)

        # Calculate diffs
        # shift(1) to get previous value
        # diff = col - col.shift(1)

        # We can use pl.col(col_name).diff() directly.

        # We need to compare duration with frequency.
        # Polars doesn't easily parse '1h' to duration in python side without helper,
        # but we can use it in expressions?
        # Actually, we can use pl.duration(hours=1) etc, but parsing '1h' is manual.
        # However, we can use `pl.col("diff") > pl.duration(...)` if we parse it.

        # Let's try to rely on Polars string duration parsing if possible, or implement simple parser.
        # Simple parser for '1h', '1d', '15m', '30s'.

        def parse_duration_string(s: str) -> pl.Expr:
            """Parse '1h', '15m', '5ms' and friends into a Polars duration.

            The two-character suffixes are checked *first*. They used to come
            last, after `unit = s[-1]; value = int(s[:-1])`, so '5ms' read its
            unit as 's' and then failed on `int('5m')`::

                frequency='5ms'   -> error: invalid literal for int(): '5m'
                frequency='100us' -> error: invalid literal for int(): '100u'
                frequency='250ns' -> error: invalid literal for int(): '250n'

            The millisecond, microsecond and nanosecond branches were written
            and could never be reached.
            """
            if not s:
                return pl.duration()
            two_char = ("ms", "us", "ns")
            for suffix in two_char:
                if s.endswith(suffix):
                    digits = s[: -len(suffix)]
                    if digits.isdigit():
                        value = int(digits)
                        if suffix == "ms":
                            return pl.duration(milliseconds=value)
                        if suffix == "us":
                            return pl.duration(microseconds=value)
                        return pl.duration(nanoseconds=value)
                    # 'bogus' also ends in 'us'. Fall through to the one-char
                    # check rather than calling int('bog').
                    break
            unit = s[-1]
            digits = s[:-1]
            if unit not in {"d", "h", "m", "s", "w"} or not digits.isdigit():
                raise ValueError(f"Unknown duration format: {s!r}")
            value = int(digits)
            if unit == "d":
                return pl.duration(days=value)
            if unit == "h":
                return pl.duration(hours=value)
            if unit == "m":
                return pl.duration(minutes=value)
            if unit == "s":
                return pl.duration(seconds=value)
            return pl.duration(weeks=value)

        freq_dur = parse_duration_string(frequency)
        tol_dur = parse_duration_string(tolerance) if tolerance else pl.duration()

        threshold = freq_dur + tol_dur

        # Calculate gaps
        # We need to collect to check diffs effectively or use expressions.
        # Using expressions:
        # count where diff > threshold

        gap_count = (
            sorted_df.select(pl.col(col_name).diff().alias("diff"))
            .filter(pl.col("diff") > threshold)
            .collect()
            .height
        )

        return MetricResult(value=gap_count)

    except Exception as e:
        logger.error(f"Error calculating gap_detection: {e}")
        return MetricResult(value=None, error=str(e))


@register(
    description="Check for data arriving after an expected cutoff timestamp",
    parameters={
        "cutoff_timestamp": {
            "type": str,
            "required": True,
            "description": "ISO format timestamp. Rows with timestamp > cutoff are considered late.",
        },
    },
)
def late_arriving_data(df: pl.LazyFrame, cutoff_timestamp: str) -> MetricResult:
    """Check for data arriving after an expected cutoff timestamp.

    Args:
        df: LazyFrame with one temporal column.
        cutoff_timestamp: ISO string (e.g. '2023-01-01T00:00:00').

    Returns:
        Percentage of rows that are NOT late (i.e. timestamp <= cutoff).
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None, error="No columns in slice - nothing to check.")

    col_name = col_names[0]

    try:
        # Parse cutoff
        # We rely on Polars string-to-datetime casting or python datetime parsing
        from datetime import datetime

        cutoff_dt = datetime.fromisoformat(cutoff_timestamp)

        # We need to ensure the column is comparable.
        # If it's a string, we might need to cast.
        # But usually we expect temporal column.

        # Count late rows
        stats = df.select(
            pl.col(col_name).is_not_null().sum().alias("total"),
            pl.col(col_name)
            .filter(pl.col(col_name) > cutoff_dt)
            .count()
            .alias("late_count"),
        ).collect()

        total = stats.item(0, "total")
        late_count = stats.item(0, "late_count")

        if total == 0:
            return MetricResult(value=100.0)

        # We return % of "good" data (not late)
        return MetricResult(
            value=((total - late_count) / total) * 100.0,
            details={"late_count": late_count},
        )

    except Exception as e:
        return MetricResult(value=None, error=str(e))


#: The bound `details['is_fresh']` is measured against when the caller
#: supplies none, so that flag keeps its old meaning.
DEFAULT_MAX_AGE_HOURS = 24.0


@register(
    description="Report dataset age in hours since the most recent timestamp",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "max_age_hours": {
            "type": float,
            "required": False,
            "default": None,
            "description": (
                "Maximum allowed age in hours. Supply it and exceeding it is "
                "reported as an error, which fails the run; leave it out and "
                "the metric only reports, with details['is_fresh'] measured "
                "against 24 hours. Its own docstring used to say '(for "
                "reference, not enforced here)'."
            ),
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
def data_age_hours(
    df: pl.LazyFrame,
    max_age_hours: float | None = None,
    reference_time: str | None = None,
    column: str | None = None,
) -> MetricResult:
    """Hours since the most recent timestamp. Lower is better (``max:``).

    `max_age_hours` gates. Its own docstring used to read "(for reference, not
    enforced here)" and it meant it - the parameter computed
    `details['is_fresh']` and the metric returned the age anyway::

        96 hours old, max_age_hours=1.0
          -> value 96.0, is_fresh False, error None, exit 0

    Supplying it now produces an error, which fails the run - the same shape as
    `pearson_r`'s `min_abs_correlation` and `join_key_uniqueness`'s
    `threshold`. Leaving it out keeps the reporting-only behaviour, and
    `is_fresh` is still measured against 24 hours, so nothing reading that flag
    changes. The value is thresholdable either way.

    **Not reproducible without `reference_time`.** With it omitted the age is
    measured against `datetime.now(timezone.utc)` at call time, so the same
    data gives a different answer tomorrow. Pass `reference_time` for a
    deterministic result.

    Args:
        df: LazyFrame with temporal column(s).
        max_age_hours: Maximum allowed age in hours. Unset, it does not gate.
        reference_time: Reference timestamp (ISO 8601). If None, uses datetime.now(UTC).
        column: Specific column name. If None, auto-detects first temporal column.

    Returns:
        MetricResult with:
        - value: Hours since most recent timestamp
        - details: {
            "max_timestamp": ISO string,
            "reference_time": ISO string,
            "hours_old": float,
            "is_fresh": bool,
            "column_used": str
        }

    Examples:
        >>> df = pl.DataFrame({"ts": [datetime(2026, 1, 10, 12, 0)]}).lazy()
        >>> result = data_age_hours(df, max_age_hours=24.0)
        >>> assert result.value >= 0  # Hours old
    """
    from datetime import datetime, timezone

    schema = df.collect_schema()
    col_names = schema.names()

    # Find temporal column
    target_col = None
    if column:
        if column not in col_names:
            return MetricResult(value=None, error=f"Column '{column}' not found")
        target_col = column
    else:
        # Auto-detect first Datetime column
        for name in col_names:
            col_type = schema[name]
            if col_type == pl.Datetime:
                target_col = name
                break

    if not target_col:
        return MetricResult(value=None, error="No temporal columns found")

    # Parse or get reference time
    try:
        if reference_time:
            # Parse ISO 8601 string
            ref_dt = datetime.fromisoformat(reference_time.replace("Z", "+00:00"))
            if ref_dt.tzinfo is None:
                ref_dt = ref_dt.replace(tzinfo=timezone.utc)
        else:
            ref_dt = datetime.now(timezone.utc)
    except (ValueError, AttributeError) as e:
        return MetricResult(value=None, error=f"Invalid reference_time: {e}")

    try:
        # Get max timestamp
        max_result = df.select(pl.col(target_col).max().alias("max_ts")).collect()

        if max_result.is_empty():
            return MetricResult(value=None, error="Dataset is empty")

        max_ts = max_result["max_ts"][0]

        if max_ts is None:
            return MetricResult(value=None, error="All timestamps are null")

        # Ensure max_ts is timezone-aware
        if max_ts.tzinfo is None:
            max_ts = max_ts.replace(tzinfo=timezone.utc)

        # Calculate age in hours
        delta = ref_dt - max_ts
        hours_old = delta.total_seconds() / 3600.0

        # `is_fresh` keeps its old meaning when no bound was supplied, so
        # anything reading that flag is unaffected by the new default.
        effective_max = (
            DEFAULT_MAX_AGE_HOURS if max_age_hours is None else max_age_hours
        )
        is_fresh = hours_old <= effective_max

        details = {
            "max_timestamp": max_ts.isoformat(),
            "reference_time": ref_dt.isoformat(),
            "hours_old": round(hours_old, 2),
            "is_fresh": is_fresh,
            "max_age_hours": effective_max,
            "column_used": target_col,
        }

        if max_age_hours is not None and not is_fresh:
            return MetricResult(
                value=round(hours_old, 2),
                error=(
                    f"Data is {round(hours_old, 2)}h old, older than the "
                    f"{max_age_hours}h allowed."
                ),
                details=details,
            )

        return MetricResult(value=round(hours_old, 2), details=details)

    except Exception as e:
        return MetricResult(value=None, error=str(e))
