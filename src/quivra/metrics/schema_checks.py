from typing import Dict, List, Optional

import polars as pl

from quivra.metric_result import MetricResult
from quivra.registry import register


def _normalize_type(type_str: str) -> str:
    """Normalize type string for comparison.

    Handles case sensitivity and common type aliases.
    """
    normalized = type_str.lower()

    # Handle common aliases
    aliases = {"string": "utf8", "int": "int64", "float": "float64", "bool": "boolean"}

    return aliases.get(normalized, normalized)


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
        # We need to collect schema to check types
        schema = df.collect_schema()

        missing_cols = []
        type_mismatches = []

        for col, expected_type_str in expected_schema.items():
            if col not in schema:
                missing_cols.append(col)
                continue

            actual_type = schema[col]
            expected_norm = _normalize_type(expected_type_str)
            actual_norm = _normalize_type(str(actual_type))

            if expected_norm != actual_norm:
                type_mismatches.append(
                    f"{col}: expected {expected_type_str}, got {actual_type}"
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
        count = df.select(pl.len()).collect().item()

        if min_rows is not None and count < min_rows:
            return MetricResult(
                value=1, details={"actual_rows": count, "min_rows": min_rows}
            )

        if max_rows is not None and count > max_rows:
            return MetricResult(
                value=1, details={"actual_rows": count, "max_rows": max_rows}
            )

        return MetricResult(value=0, details={"actual_rows": count})


@register
def schema_drift(df: pl.LazyFrame, reference_schema: dict[str, str]) -> MetricResult:
    """Detect schema drift by comparing current schema to a reference schema.

    Calculates a drift score based on added, removed, and type-changed columns.
    A score of 0.0 indicates no drift (perfect match), while 1.0 indicates
    complete drift (all columns changed).

    Parameters:
        df: The DataFrame to check
        reference_schema: Dict mapping column names to expected type strings.
                         Example: {"col1": "Int64", "col2": "Utf8"}

    Returns:
        MetricResult with:
        - value: Drift score between 0.0 (no drift) and 1.0 (complete drift)
        - details: Dictionary containing:
            - added_columns: List of columns in current but not in reference
            - removed_columns: List of columns in reference but not in current
            - type_changes: List of dicts with column, expected, and actual types
            - reference_column_count: Number of columns in reference schema
            - current_column_count: Number of columns in current schema
            - drift_score: Same as value (for clarity in output)

    Raises:
        ValueError: If reference_schema is empty

    Example:
        >>> reference = {"id": "Int64", "name": "Utf8", "age": "Int64"}
        >>> result = schema_drift(df, reference_schema=reference)
        >>> result.value  # e.g., 0.25 if 1 out of 4 columns changed
    """
    if not reference_schema:
        raise ValueError("reference_schema cannot be empty")

    # Collect current schema
    schema = df.collect_schema()
    current_cols = set(schema.names())
    reference_cols = set(reference_schema.keys())

    # Identify added and removed columns
    added_columns = sorted(current_cols - reference_cols)
    removed_columns = sorted(reference_cols - current_cols)

    # Identify type changes for columns present in both
    type_changes = []
    common_cols = reference_cols & current_cols

    for col in sorted(common_cols):
        expected_type_str = reference_schema[col]
        actual_type_str = str(schema[col])

        expected_norm = _normalize_type(expected_type_str)
        actual_norm = _normalize_type(actual_type_str)

        if expected_norm != actual_norm:
            type_changes.append(
                {
                    "column": col,
                    "expected": expected_type_str,
                    "actual": actual_type_str,
                }
            )

    # Calculate drift score
    total_changes = len(added_columns) + len(removed_columns) + len(type_changes)
    max_cols = max(len(reference_cols), len(current_cols))
    drift_score = total_changes / max_cols if max_cols > 0 else 0.0

    # Build detailed response
    details = {
        "added_columns": added_columns,
        "removed_columns": removed_columns,
        "type_changes": type_changes,
        "reference_column_count": len(reference_cols),
        "current_column_count": len(current_cols),
        "drift_score": drift_score,
    }

    return MetricResult(value=drift_score, details=details)
