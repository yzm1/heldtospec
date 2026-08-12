from typing import List, Literal, Optional, Union

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register(
    description="Check percentage of values matching regex pattern",
    parameters={
        "pattern": {
            "type": str,
            "required": True,
            "description": "Regex pattern to match against values",
        },
        "case_sensitive": {
            "type": bool,
            "required": False,
            "default": True,
            "description": "Whether matching is case-sensitive",
        },
    },
)
def regex_match(
    df_slice: pl.LazyFrame, pattern: str, case_sensitive: bool = True
) -> MetricResult:
    """Calculate percentage of non-null values matching regex pattern.

    Args:
        df_slice: LazyFrame containing single column to check
        pattern: Regex pattern to match
        case_sensitive: Whether to perform case-sensitive matching

    Returns:
        Percentage of non-null values matching pattern (0-100)
    """
    import re

    col_name = df_slice.collect_schema().names()[0]

    # Compile pattern
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        compiled_pattern = re.compile(pattern, flags)
    except re.error as e:
        raise ValueError(f"Invalid regex pattern '{pattern}': {e}") from e

    # Collect data
    data = df_slice.select(col_name).collect()
    values = data[col_name].to_list()

    # Filter out nulls
    non_null_values = [v for v in values if v is not None]
    if not non_null_values:
        return MetricResult(value=0.0)

    # Count matches
    matches = sum(1 for v in non_null_values if compiled_pattern.search(str(v)))

    percentage = (matches / len(non_null_values)) * 100
    return MetricResult(value=round(percentage, 2))


@register(
    description="Check if string values match a specific date/time format",
    parameters={
        "format": {
            "type": str,
            "required": True,
            "description": "Date/time format string (e.g. '%Y-%m-%d')",
        },
    },
)
def date_format_consistency(df: pl.LazyFrame, format: str) -> MetricResult:
    """Check if string values match a specific date/time format.

    Args:
        df: LazyFrame containing a single string column.
        format: Date/time format string (e.g. '%Y-%m-%d').

    Returns:
        Percentage of non-null values that match the format.
    """
    schema = df.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=100.0)

    col_name = col_names[0]
    col_type = schema[col_name]

    if col_type != pl.String:
        logger.warning(
            f"date_format_consistency: applied to non-String column '{col_name}' ({col_type}). Returning None."
        )
        return MetricResult(value=None)

    try:
        # Use str.to_datetime(format, strict=False) to check validity.
        # It returns null if parsing fails.

        stats = df.select(
            [
                pl.col(col_name).is_not_null().sum().alias("total_count"),
                pl.col(col_name)
                .filter(pl.col(col_name).is_not_null())
                .str.to_datetime(format=format, strict=False)
                .is_not_null()
                .sum()
                .alias("valid_count"),
            ]
        ).collect()

        total_count = stats["total_count"][0]
        valid_count = stats["valid_count"][0]

        if total_count == 0:
            return MetricResult(value=100.0)

        return MetricResult(value=(valid_count / total_count) * 100.0)

    except Exception as e:
        logger.error(f"Error calculating date_format_consistency: {e}")
        return MetricResult(value=None, error=str(e))
