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
