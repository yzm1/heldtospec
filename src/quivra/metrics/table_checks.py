from datetime import datetime, timezone

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check if columns appear in the expected order",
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


@register
class PrimaryKeyValid:
    """Checks if a set of columns forms a valid primary key (unique and non-null).

    Parameters:
        key_columns: List of column names forming the primary key.

    Returns:
        Count of invalid rows (rows with nulls in PK columns OR duplicate PK combinations).
        Note: For duplicates, all occurrences are counted as invalid?
        Actually, usually we count duplicates as (total - unique).
        And nulls as count of rows with any null in key.

        Let's return total invalid rows.
        If a row has nulls, it's invalid.
        If a row is a duplicate, it's invalid (except maybe one instance, but usually PK violation means the set is invalid).

        Let's return:
        - count of rows with nulls in key columns
        - count of duplicate key combinations (total rows - unique key combinations)

        Value = sum of these? Or just return 0 if valid, >0 if invalid?
        Let's return the count of "problematic" rows.

        Problematic rows = Rows with Nulls + (Total Rows - Unique Rows)
        (Assuming rows with nulls are also counted in total/unique logic, which might be tricky.
         Polars unique() handles nulls as values.
         But PK usually forbids nulls.
         So first check nulls.
         Then check uniqueness.)
    """

    name = "primary_key_valid"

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

            # 2. Check for Duplicates
            # We want to check uniqueness of the key combination
            total_rows = df.select(pl.len()).collect().item()
            unique_rows = (
                df.select(key_columns).unique().select(pl.len()).collect().item()
            )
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
    parameters={
        "partition_cols": {
            "type": list,
            "required": True,
            "description": "List of columns to partition by",
        },
    },
)
def partition_balance(df: pl.LazyFrame, partition_cols: list[str]) -> MetricResult:
    """Check if partitions are roughly equal sized.

    Calculates the size of each partition group.
    Returns the ratio of min_size / max_size * 100.0.
    100.0 means perfectly balanced (all groups same size).
    0.0 means extremely imbalanced (one group has 0 rows? No, min size > 0 usually).
    Small value means high imbalance.

    Args:
        df: LazyFrame to check.
        partition_cols: List of columns to group by.

    Returns:
        MetricResult with value (0-100).
    """
    schema = df.collect_schema()
    missing = [col for col in partition_cols if col not in schema.names()]
    if missing:
        return MetricResult(value=None, error=f"Missing partition columns: {missing}")

    try:
        # Group by partition columns and count
        counts = df.group_by(partition_cols).len().collect()

        if counts.height == 0:
            # Empty dataframe
            return MetricResult(value=100.0, details={"min": 0, "max": 0})

        sizes = counts["len"]
        min_size = sizes.min()
        max_size = sizes.max()
        mean_size = sizes.mean()
        std_dev = sizes.std()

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
