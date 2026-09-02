from datetime import datetime, timezone

import polars as pl

from heldtospec.capabilities import MetricInputMode
from heldtospec.log import logger
from heldtospec.metric_result import MetricResult
from heldtospec.registry import register


@register(
    description="Check if columns appear in the expected order",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "expected_columns": {
            "type": list,
            "required": True,
            "description": "List of column names in expected order",
        },
        "strict": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "If True, columns must match exactly. If False, checks relative order of present columns.",
        },
    },
)
def column_order_check(
    df: pl.LazyFrame, expected_columns: list, strict: bool = True
) -> MetricResult:
    """Check if columns appear in the expected order.

    Args:
        df: LazyFrame to check.
        expected_columns: List of column names in expected order.
        strict: If True, columns must match exactly (no extra, no missing).
                If False, checks that the columns present in both lists appear in the correct relative order.

    Returns 100.0 if the order is correct and 0.0 otherwise, so the rule is
    ``min: 100``. A failing check also carries an `error`, which fails the run
    on its own - see the note in the module's audit entry; `schema_match` in
    `schema_checks.py` does the same job and does not.

    Directions in this module are not uniform, so state the rule explicitly:

    ====================  ================================  ==========  ======
    metric                value                             good value  rule
    ====================  ================================  ==========  ======
    column_order_check    100.0 correct / 0.0 wrong         100.0       min:
    freshness_check       100.0 fresh / 0.0 stale           100.0       min:
    partition_balance     min/max group size x 100 (0-100)  100.0       min:
    primary_key_valid     count of invalid rows             0           max:
    ====================  ================================  ==========  ======

    Three read 100 as success; `primary_key_valid` reads 0 as success.

    Returns:
        100.0 if order is correct, 0.0 otherwise.
    """
    schema = df.collect_schema()
    actual_columns = schema.names()

    if strict:
        if actual_columns == expected_columns:
            return MetricResult(value=100.0)
        else:
            return MetricResult(
                value=0.0,
                error=f"Column order mismatch. Expected: {expected_columns}, Actual: {actual_columns}",
            )
    else:
        # Non-strict: Filter actual columns to only those in expected_columns
        # and filter expected_columns to only those in actual_columns
        # Then compare.

        # Note: This logic checks if the *relative* order of the expected columns that exist in the dataframe is correct.
        # It ignores extra columns in the dataframe that are not in expected_columns.

        present_expected = [col for col in expected_columns if col in actual_columns]
        present_actual = [col for col in actual_columns if col in expected_columns]

        if present_expected == present_actual:
            return MetricResult(value=100.0)
        else:
            return MetricResult(
                value=0.0,
                error=f"Relative column order mismatch. Expected sequence: {present_expected}, Actual sequence: {present_actual}",
            )


@register(
    parameters={
        "key_columns": {
            "type": list,
            "required": True,
            "description": "Columns forming the primary key.",
        },
    },
)
class PrimaryKeyValid:
    """Rows that violate a primary key: null in any key column, or a duplicate key.

    Returns the **count of offending rows**, so 0 is a valid key and the rule
    is ``max: 0``.

    Nulls and duplicates are counted over disjoint sets of rows. They were not:
    `null_count` counted every null-keyed row, and `duplicate_count` was
    `total - unique` over the *whole* column - and Polars' `unique()` treats
    nulls as equal to each other, so N null-keyed rows were counted N times as
    nulls and another N-1 times as duplicates::

        id = [None, None, 1]              3 rows, 2 of them bad  ->  returned 3
        id = [None, None, None, 5, 5]     5 rows, 4 of them bad  ->  returned 6

    The second returns more invalid rows than the table has rows. The
    docstring this replaces worked the problem out in the open and recorded
    the hazard - "Polars unique() handles nulls as values ... which might be
    tricky" - before doing it anyway.

    Duplicates are now counted among the non-null keys only, which is also
    what SQL means by a primary key violation.

    Parameters:
        key_columns: List of column names forming the primary key.

    Directions in this module are not uniform, so state the rule explicitly:

    ====================  ================================  ==========  ======
    metric                value                             good value  rule
    ====================  ================================  ==========  ======
    column_order_check    100.0 correct / 0.0 wrong         100.0       min:
    freshness_check       100.0 fresh / 0.0 stale           100.0       min:
    partition_balance     min/max group size x 100 (0-100)  100.0       min:
    primary_key_valid     count of invalid rows             0           max:
    ====================  ================================  ==========  ======

    Three read 100 as success; `primary_key_valid` reads 0 as success.
    """

    name = "primary_key_valid"
    input_mode = MetricInputMode.SLICE

    def __call__(self, df: pl.LazyFrame, key_columns: list[str]) -> MetricResult:
        schema = df.collect_schema()
        existing_cols = set(schema.names())

        missing = [col for col in key_columns if col not in existing_cols]
        if missing:
            return MetricResult(value=None, error=f"Missing key columns: {missing}")

        try:
            # 1. Check for Nulls
            # Filter rows where ANY key column is null
            null_condition = pl.any_horizontal(
                [pl.col(c).is_null() for c in key_columns]
            )
            null_count = df.filter(null_condition).select(pl.len()).collect().item()

            # 2. Check for Duplicates, among the non-null keys only. Counting
            # over the whole column double-counted every null-keyed row, since
            # Polars' `unique()` treats nulls as equal: three nulls collapse to
            # one, contributing two "duplicates" on top of three "nulls".
            non_null = df.filter(~null_condition).select(key_columns)
            total_rows = non_null.select(pl.len()).collect().item()
            unique_rows = non_null.unique().select(pl.len()).collect().item()
            duplicate_count = total_rows - unique_rows

            total_invalid = null_count + duplicate_count

            details = {}
            if null_count > 0:
                details["null_count"] = null_count
            if duplicate_count > 0:
                details["duplicate_count"] = duplicate_count

            return MetricResult(value=total_invalid, details=details)

        except Exception as e:
            logger.error(f"Error calculating {self.name}: {e}")
            return MetricResult(value=None, error=str(e))


@register(
    description="Check if the data is fresh (most recent timestamp is within max_age_seconds)",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "timestamp_col": {
            "type": str,
            "required": True,
            "description": "Column containing timestamps",
        },
        "max_age_seconds": {
            "type": float,
            "required": True,
            "description": "Maximum allowed age in seconds",
        },
    },
)
def freshness_check(
    df: pl.LazyFrame, timestamp_col: str, max_age_seconds: float
) -> MetricResult:
    """Check if the data is fresh.

    Calculates the age of the most recent timestamp in the column.
    If age <= max_age_seconds, returns 100.0 (Pass).
    Otherwise returns 0.0 (Fail).

    Args:
        df: LazyFrame to check.
        timestamp_col: Name of the timestamp column.
        max_age_seconds: Threshold in seconds.

    Returns 100.0 when fresh and 0.0 when stale, so the rule is ``min: 100``.
    A stale result also carries an `error`, which fails the run on its own.

    The age is measured against `datetime.now(timezone.utc)` at call time, so
    this metric is deliberately not reproducible: the same data gives a
    different answer tomorrow. Naive timestamps are assumed UTC.

    Directions in this module are not uniform, so state the rule explicitly:

    ====================  ================================  ==========  ======
    metric                value                             good value  rule
    ====================  ================================  ==========  ======
    column_order_check    100.0 correct / 0.0 wrong         100.0       min:
    freshness_check       100.0 fresh / 0.0 stale           100.0       min:
    partition_balance     min/max group size x 100 (0-100)  100.0       min:
    primary_key_valid     count of invalid rows             0           max:
    ====================  ================================  ==========  ======

    Three read 100 as success; `primary_key_valid` reads 0 as success.

    Returns:
        MetricResult with value 100.0 or 0.0.
    """
    schema = df.collect_schema()
    if timestamp_col not in schema.names():
        return MetricResult(value=None, error=f"Column {timestamp_col} not found")

    try:
        max_ts = df.select(pl.col(timestamp_col).max()).collect().item()

        if max_ts is None:
            return MetricResult(
                value=None, error=f"Column {timestamp_col} is empty or all null"
            )

        now = datetime.now(timezone.utc)

        if isinstance(max_ts, datetime):
            if max_ts.tzinfo is None:
                # Assume UTC if naive
                max_ts = max_ts.replace(tzinfo=timezone.utc)

            age = (now - max_ts).total_seconds()
        elif hasattr(max_ts, "isoformat"):  # date
            # Convert to datetime at midnight UTC?
            # Or just skip?
            return MetricResult(
                value=None,
                error=f"Column {timestamp_col} is a date, not a datetime. Use a different check or cast it.",
            )
        else:
            return MetricResult(
                value=None, error=f"Column {timestamp_col} is not a datetime"
            )

        if age <= max_age_seconds:
            return MetricResult(
                value=100.0, details={"age_seconds": age, "max_ts": max_ts}
            )
        else:
            return MetricResult(
                value=0.0,
                details={"age_seconds": age, "max_ts": max_ts},
                error=f"Data is stale. Age: {age}s > {max_age_seconds}s",
            )

    except Exception as e:
        logger.error(f"Error calculating freshness_check: {e}")
        return MetricResult(value=None, error=str(e))


@register(
    description="Check if partitions are roughly equal sized",
    input_mode=MetricInputMode.SLICE,
    parameters={
        "partition_cols": {
            "type": list,
            "required": True,
            "description": "List of columns to partition by",
        },
    },
)
def partition_balance(df: pl.LazyFrame, partition_cols: list[str]) -> MetricResult:
    """How even the partition sizes are: smallest group over largest, x 100.

    100.0 means every group is the same size and smaller means more skew, so
    the rule is ``min:``. The floor is not 0 - `group_by().len()` never yields
    an empty group, so the smallest possible score is `100 / max_size`, and a
    99:1 split scores 1.01 rather than 0. The docstring this replaces claimed
    0.0 for "extremely imbalanced" while wondering in the same line whether
    that was reachable; it is not.

    An empty frame returns `None`, not 100.0. There is no balance to have an
    opinion about, and "perfectly balanced" is a false statement about a table
    with no rows.

    Args:
        df: LazyFrame to check.
        partition_cols: List of columns to group by.

    Directions in this module are not uniform, so state the rule explicitly:

    ====================  ================================  ==========  ======
    metric                value                             good value  rule
    ====================  ================================  ==========  ======
    column_order_check    100.0 correct / 0.0 wrong         100.0       min:
    freshness_check       100.0 fresh / 0.0 stale           100.0       min:
    partition_balance     min/max group size x 100 (0-100)  100.0       min:
    primary_key_valid     count of invalid rows             0           max:
    ====================  ================================  ==========  ======

    Three read 100 as success; `primary_key_valid` reads 0 as success.
    """
    schema = df.collect_schema()
    missing = [col for col in partition_cols if col not in schema.names()]
    if missing:
        return MetricResult(value=None, error=f"Missing partition columns: {missing}")

    try:
        # Group by partition columns and count
        counts = df.group_by(partition_cols).len().collect()

        if counts.height == 0:
            # An empty frame has no balance to report. Returning 100.0 called
            # it "perfectly balanced", which passes a `min: 100` gate on a
            # table with no rows.
            return MetricResult(
                value=None,
                details={"partition_count": 0},
                error="No rows to partition - balance is undefined.",
            )

        summary = counts.select(
            pl.col("len").min().alias("min_size"),
            pl.col("len").max().alias("max_size"),
            pl.col("len").mean().alias("mean_size"),
            pl.col("len").std().alias("std_dev"),
        ).row(0, named=True)
        min_size = int(summary["min_size"])
        max_size = int(summary["max_size"])
        mean_size = float(summary["mean_size"])
        std_dev_value = summary["std_dev"]
        std_dev = float(std_dev_value) if std_dev_value is not None else None

        if max_size == 0:
            # Should not happen if height > 0, unless all counts are 0?
            return MetricResult(value=100.0)

        balance_score = (min_size / max_size) * 100.0

        details = {
            "min_size": min_size,
            "max_size": max_size,
            "mean_size": mean_size,
            "std_dev": std_dev,
            "partition_count": counts.height,
        }

        return MetricResult(value=balance_score, details=details)

    except Exception as e:
        logger.error(f"Error calculating partition_balance: {e}")
        return MetricResult(value=None, error=str(e))
