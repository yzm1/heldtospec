from typing import Optional

import polars as pl

from quivra.log import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class StringLengthRange:
    """Checks if the length of string values is within [min_length, max_length].

    Returns the count of strings with length OUTSIDE the specified range.
    Only applies to string columns.
    """

    name = "string_length_range"

    def __call__(
        self,
        df: pl.LazyFrame,
        min_length: int | None = None,
        max_length: int | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        # Check if column is string type
        dtype = schema[col_name]
        if dtype != pl.String and dtype != pl.Utf8:
            return MetricResult(
                value=None,
                error=f"Column {col_name} is not a string column (type: {dtype})",
            )

        try:
            condition = None
            str_len = pl.col(col_name).str.len_chars()

            if min_length is not None:
                min_cond = str_len < min_length
                condition = min_cond

            if max_length is not None:
                max_cond = str_len > max_length
                condition = (
                    (condition | max_cond) if condition is not None else max_cond
                )

            if condition is None:
                return MetricResult(value=0)

            invalid_count = df.filter(condition).select(pl.len()).collect().item()
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register
class LeadingTrailingWhitespace:
    """Checks for leading or trailing whitespace in string values.

    Returns the count of strings that have leading or trailing whitespace.
    """

    name = "leading_trailing_whitespace"

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        # Check if column is string type
        dtype = schema[col_name]
        if dtype != pl.String and dtype != pl.Utf8:
            return MetricResult(
                value=None,
                error=f"Column {col_name} is not a string column (type: {dtype})",
            )

        try:
            # Regex for leading whitespace: ^\s
            # Regex for trailing whitespace: \s$
            # We want to count if EITHER matches
            pattern = r"^\s|\s$"
            invalid_count = (
                df.filter(pl.col(col_name).str.contains(pattern))
                .select(pl.len())
                .collect()
                .item()
            )

            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))
