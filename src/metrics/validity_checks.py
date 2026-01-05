# metrics/validity_checks.py


from datetime import date, datetime
from typing import Any, List, Literal, Optional, Union

import polars as pl

from quivra.log import logger  # Import logger
from quivra.metric_result import MetricResult
from quivra.registry import MetricCategory, register


# TRLValueRangeCheck
@register
class TRLValueRangeCheck:
    """Checks % of numeric TRL scores within the valid range [1, 9] (inclusive)."""

    name = "trl_value_range_check_1_9"
    min_val = 1.0
    max_val = 9.0

    def __call__(self, df: pl.LazyFrame) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=100.0)
        col_name = col_names[0]
        try:
            if col_name not in schema or not schema[col_name].is_numeric():
                logger.warning(
                    f"Metric '{self.name}' applied to non-numeric/missing column '{col_name}'."
                )
                return MetricResult(value=None)

            stats = df.select(
                [
                    pl.col(col_name).is_not_null().sum().alias("non_null_count"),
                    pl.col(col_name)
                    .filter(
                        pl.col(col_name).is_not_null()
                        & (pl.col(col_name) >= self.min_val)
                        & (pl.col(col_name) <= self.max_val)
                    )
                    .count()
                    .alias("in_range_count"),
                ]
            ).collect()

            non_null_count = stats.item(0, "non_null_count")
            in_range_count = stats.item(0, "in_range_count")

            if non_null_count == 0:
                return MetricResult(value=100.0)

            return MetricResult(value=(in_range_count / non_null_count) * 100.0)
        except Exception as e:
            logger.error(f"Error in {self.name} for column '{col_name}': {e}")
            return MetricResult(value=None, error=str(e))


# AdoptionCategoryCheck
@register
class AdoptionCategoryCheck:
    """Checks the percentage of values in a column that are valid adoption categories."""

    name = "AdoptionCategoryCheck"

    # Class variable for valid categories
    valid_categories = {
        "Innovators",
        "Early Adopters",
        "Early Majority",
        "Laggards",
    }

    def __call__(self, column_lf: pl.LazyFrame) -> MetricResult:
        schema = column_lf.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=100.0)

        col_name = col_names[0]
        try:
            if col_name not in schema or schema[col_name] != pl.String:
                logger.warning(
                    f"Metric '{self.name}' applied to non-String or missing column '{col_name}'. Type was: {schema.get(col_name)}. Returning None."
                )
                return MetricResult(value=None)

            df = column_lf.collect()
            series = df.get_column(col_name)
            non_null_series = series.drop_nulls()
            non_null_count = len(non_null_series)

            if non_null_count == 0:
                return MetricResult(value=100.0)

            # FIXED: Access class variable using self.valid_categories
            valid_count = non_null_series.is_in(list(self.valid_categories)).sum()

            return MetricResult(value=(valid_count / non_null_count) * 100.0)
        except Exception as e:
            # Log the error, including the specific NameError if it occurs
            logger.error(
                f"Error in {self.name} for column '{col_name}': {e}", exc_info=True
            )
            # Return None on processing errors
            return MetricResult(value=None, error=str(e))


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


@register(
    description="Check percentage of values in an allowed set",
    parameters={
        "allowed": {
            "type": list,
            "required": True,
            "description": "Allowed values (list)",
        }
    },
)
def enum_check(df_slice: pl.LazyFrame, allowed: list) -> MetricResult:
    """Calculate percentage of non-null values contained in allowed."""

    schema = df_slice.collect_schema()
    col_names = schema.names()
    if not col_names:
        return MetricResult(value=None)

    col_name = col_names[0]
    data = df_slice.select(col_name).collect()
    values = data[col_name].to_list()

    non_null_values = [v for v in values if v is not None]
    if not non_null_values:
        return MetricResult(value=100.0)

    allowed_set = {str(v) for v in allowed}
    matches = sum(1 for v in non_null_values if str(v) in allowed_set)

    return MetricResult(value=(matches / len(non_null_values)) * 100.0)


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
                if condition is not None:
                    condition = condition | max_cond
                else:
                    condition = max_cond

            if condition is None:
                # No range specified, so 0 invalid values
                return MetricResult(value=0)

            # Count rows where condition is true
            invalid_count = df.filter(condition).collect().height
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register
class AllowedValues:
    """Checks if values in a column are present in a whitelist of allowed values.

    Returns the count of values that are NOT in the allowed list.
    """

    name = "allowed_values"

    def __call__(self, df: pl.LazyFrame, values: list[Any]) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Filter for values NOT in the allowed list
            # is_in returns boolean, ~ negates it
            invalid_count = df.filter(~pl.col(col_name).is_in(values)).collect().height
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


@register
class ForbiddenValues:
    """Checks if values in a column are present in a blacklist of forbidden values.

    Returns the count of values that ARE in the forbidden list.
    """

    name = "forbidden_values"

    def __call__(self, df: pl.LazyFrame, values: list[Any]) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]

        try:
            # Filter for values IN the forbidden list
            invalid_count = df.filter(pl.col(col_name).is_in(values)).collect().height
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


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
                if condition is not None:
                    condition = condition | max_cond
                else:
                    condition = max_cond

            if condition is None:
                return MetricResult(value=0)

            invalid_count = df.filter(condition).collect().height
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
                df.filter(pl.col(col_name).str.contains(pattern)).collect().height
            )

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


@register
class FutureDateCheck:
    """Checks if dates are in the future relative to a reference date (default: now).

    Returns the count of values that are strictly greater than the reference date.
    """

    name = "future_date_check"

    def __call__(
        self,
        df: pl.LazyFrame,
        reference_date: str | datetime | date | None = None,
    ) -> MetricResult:
        schema = df.collect_schema()
        col_names = schema.names()
        if not col_names:
            return MetricResult(value=None, error="No columns in DataFrame")

        col_name = col_names[0]
        col_type = schema[col_name]

        try:
            if reference_date is None:
                ref_val = datetime.now()
                # If column is Date, use date()
                if col_type == pl.Date:
                    ref_val = ref_val.date()
            else:
                ref_val = reference_date
                # If string provided, let Polars handle comparison or parse it?
                # Polars can compare Date/Datetime with python objects usually.

            # Filter for values > ref_val
            invalid_count = df.filter(pl.col(col_name) > ref_val).collect().height
            return MetricResult(value=invalid_count)

        except Exception as e:
            logger.error(f"Error calculating {self.name} for {col_name}: {e}")
            return MetricResult(value=None, error=str(e))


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
            if strict:
                # Violation: diff <= 0
                condition = diff_expr <= 0
            else:
                # Violation: diff < 0
                condition = diff_expr < 0
        elif direction == "decreasing":
            if strict:
                # Violation: diff >= 0
                condition = diff_expr >= 0
            else:
                # Violation: diff > 0
                condition = diff_expr > 0
        else:
            return MetricResult(value=None, error=f"Invalid direction: {direction}")

        # Filter where condition is true
        # Note: diff() returns null for first element. Comparison with null is null (false-y in filter usually, or null).
        # We want to ignore the first element (null diff).
        # Polars: (null <= 0) is null. filter(null) drops the row.
        # So we are good.

        invalid_count = df.filter(condition).collect().height

        return MetricResult(value=invalid_count)

    except Exception as e:
        logger.error(f"Error calculating monotonic_check for {col_name}: {e}")
        return MetricResult(value=None, error=str(e))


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

            is_scalar = (
                preview.height == 1 and df.select(pl.len()).collect().item(0, 0) > 1
            )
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
