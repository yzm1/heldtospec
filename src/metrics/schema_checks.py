from typing import Dict, List, Optional

import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


@register
class SchemaMatch:
    """Checks if the DataFrame schema matches the expected schema.

    Parameters:
        expected_schema: A dictionary mapping column names to expected type strings.
                         Example: {"col1": "Int64", "col2": "Utf8"}
    """

    name = "schema_match"

    def __call__(
        self, df: pl.LazyFrame, expected_schema: dict[str, str]
    ) -> MetricResult:
        # Normalize expected schema
        expected_schema_norm = {k: v.lower() for k, v in expected_schema.items()}

        # We need to collect schema to check types
        schema = df.collect_schema()

        missing_cols = []
        type_mismatches = []

        for col, expected_type_str in expected_schema_norm.items():
            if col not in schema:
                missing_cols.append(col)
                continue

            actual_type = schema[col]
            actual_type_str = str(actual_type).lower()

            # Handle some common variations
            if expected_type_str == "string":
                expected_type_str = "utf8"
            if expected_type_str == "int":
                expected_type_str = "int64"
            if expected_type_str == "float":
                expected_type_str = "float64"
            if expected_type_str == "bool":
                expected_type_str = "boolean"

            if actual_type_str == "string":
                actual_type_str = "utf8"

            if expected_type_str != actual_type_str:
                type_mismatches.append(
                    f"{col}: expected {expected_type_str}, got {actual_type_str}"
                )

        if missing_cols or type_mismatches:
            details = {}
            if missing_cols:
                details["missing_columns"] = missing_cols
            if type_mismatches:
                details["type_mismatches"] = type_mismatches
            return MetricResult(value=0.0, details=details)

        return MetricResult(value=1.0)


@register
class ColumnExistence:
    """Checks if the specified columns exist in the DataFrame.

    Parameters:
        required_columns: A list of column names that must exist.
    """

    name = "column_existence"

    def __call__(self, df: pl.LazyFrame, required_columns: list[str]) -> MetricResult:
        schema = df.collect_schema()
        existing_cols = set(schema.names())

        missing = [col for col in required_columns if col not in existing_cols]

        if missing:
            return MetricResult(value=0.0, details={"missing_columns": missing})

        return MetricResult(value=1.0)


@register
class NoExtraColumns:
    """Checks if the DataFrame contains any columns NOT in the allowed list.

    Parameters:
        allowed_columns: A list of allowed column names.

    Returns:
        Count of extra columns.
    """

    name = "no_extra_columns"

    def __call__(self, df: pl.LazyFrame, allowed_columns: list[str]) -> MetricResult:
        schema = df.collect_schema()
        existing_cols = schema.names()
        allowed_set = set(allowed_columns)

        extra = [col for col in existing_cols if col not in allowed_set]

        if extra:
            return MetricResult(value=len(extra), details={"extra_columns": extra})

        return MetricResult(value=0)


@register
class RowCountRange:
    """Checks if the row count is within [min_rows, max_rows].

    Returns:
        0 if valid, 1 if invalid.
    """

    name = "row_count_range"

    def __call__(
        self, df: pl.LazyFrame, min_rows: int | None = None, max_rows: int | None = None
    ) -> MetricResult:
        count = df.collect().height

        if min_rows is not None and count < min_rows:
            return MetricResult(
                value=1, details={"actual_rows": count, "min_rows": min_rows}
            )

        if max_rows is not None and count > max_rows:
            return MetricResult(
                value=1, details={"actual_rows": count, "max_rows": max_rows}
            )

        return MetricResult(value=0, details={"actual_rows": count})
