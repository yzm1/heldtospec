# metrics/validity_checks.py


from typing import Literal

import polars as pl

from quivra.log import logger  # Import logger
from quivra.metric_result import MetricResult
from quivra.registry import register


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
            return MetricResult(value=100.0, details={"passed": 0, "total": 0})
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
                return MetricResult(value=100.0, details={"passed": 0, "total": 0})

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
            return MetricResult(value=100.0, details={"passed": 0, "total": 0})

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
                return MetricResult(value=100.0, details={"passed": 0, "total": 0})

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
        return MetricResult(value=100.0, details={"passed": 0, "total": 0})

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
        return MetricResult(value=100.0, details={"passed": 0, "total": 0})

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
        return MetricResult(value=100.0, details={"passed": 0, "total": 0})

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

@register(
    description="Evaluate a Polars expression (SQL syntax)",
    parameters={
        "expression": {
            "type": str,
            "required": True,
            "description": "Polars/SQL expression string",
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
    """Evaluate a Polars SQL expression."""
    try:
        expr = pl.sql_expr(expression)
    except Exception as e:
        raise ValueError(f"Invalid Polars expression '{expression}': {e}") from e

    try:
        if mode == "scalar":
            result = df.select(expr).collect().item()
            try:
                val = float(result) if result is not None else None
                return MetricResult(value=val)
            except (ValueError, TypeError):
                return MetricResult(value=None, error=f"Scalar result '{result}' is not numeric")
        
        elif mode == "boolean":
            stats = df.select([
                pl.len().alias("total"),
                expr.sum().alias("matches")
            ]).collect()
            
            total = stats.item(0, "total")
            matches = stats.item(0, "matches")
            
            if total == 0:
                return MetricResult(value=100.0, details={"passed": 0, "total": 0})
            
            matches = matches or 0
            return MetricResult(value=(matches / total) * 100.0, details={"passed": matches, "total": total})
            
        else: # auto
            res_df = df.select(expr).collect()
            col_name = res_df.columns[0]
            dtype = res_df.schema[col_name]
            
            if dtype == pl.Boolean:
                total = res_df.height
                matches = res_df[col_name].sum() or 0
                if total == 0: return MetricResult(value=100.0, details={"passed": 0, "total": 0})
                return MetricResult(value=(matches / total) * 100.0, details={"passed": matches, "total": total})
            else:
                if res_df.height == 1:
                    val = res_df.item()
                    try:
                        return MetricResult(value=float(val) if val is not None else None)
                    except (ValueError, TypeError):
                         return MetricResult(value=None, error=f"Result '{val}' is not numeric")
                else:
                    return MetricResult(value=None, error="Expression returned multiple rows but not boolean")

    except Exception as e:
        return MetricResult(value=None, error=str(e))
