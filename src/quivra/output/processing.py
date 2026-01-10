"""Processing utilities for metric results."""

import json
from typing import Any

import polars as pl

from ..log import logger
from ..metric_result import MetricResult


def results_to_dataframe(results: list[dict[str, Any]]) -> pl.DataFrame:
    """Convert evaluator results to Polars DataFrame with proper serialization.

    Handles MetricResult objects and legacy dict results, serializing complex
    types (dict, list) to JSON strings for robust DataFrame creation.

    Args:
        results: List of result dicts from evaluator, may contain:
            - metric: str - metric name
            - column: str | None - column name if applicable
            - value: Any - metric value (can be MetricResult)
            - task_name: str - task name
            - other metadata fields

    Returns:
        DataFrame with columns: task_name, metric, column, value, and
        optionally details, error, plus any metadata fields.

    Examples:
        >>> from quivra.metric_result import MetricResult
        >>> results = [
        ...     {"metric": "row_count", "value": MetricResult(value=100),
        ...      "task_name": "task1", "column": None}
        ... ]
        >>> df = results_to_dataframe(results)
        >>> "value" in df.columns
        True
    """
    if not results:
        # Return empty DataFrame with expected schema
        return pl.DataFrame(
            schema={
                "task_name": pl.String,
                "metric": pl.String,
                "column": pl.String,
                "value": pl.String,
            }
        )

    processed_rows: list[dict[str, Any]] = []

    for result in results:
        row = result.copy()
        value = row.get("value")

        # If value is a MetricResult, extract its components
        if isinstance(value, MetricResult):
            metric_dict = value.to_output_row()
            row["value"] = metric_dict.get("value")

            # Add details and error if present
            if "details" in metric_dict:
                row["details"] = metric_dict["details"]
            if "error" in metric_dict:
                row["error"] = metric_dict["error"]
        else:
            # Legacy value - serialize complex types
            row["value"] = _serialize_value(value, result.get("metric", "unknown"))

        processed_rows.append(row)

    # Create DataFrame
    df = pl.DataFrame(processed_rows)

    # Ensure proper column ordering if all columns exist
    desired_order = ["task_name", "metric", "column", "value"]
    optional_cols = ["details", "error"]

    # Build final column order
    columns_order = []
    for col in desired_order:
        if col in df.columns:
            columns_order.append(col)

    # Add optional columns
    for col in optional_cols:
        if col in df.columns:
            columns_order.append(col)

    # Add remaining metadata columns
    for col in df.columns:
        if col not in columns_order:
            columns_order.append(col)

    # Reorder DataFrame
    if columns_order:
        logger.debug(f"Reordering output columns to: {columns_order}")
        df = df.select(columns_order)

    return df.select(columns_order)


def _serialize_value(value: Any, metric_name: str) -> Any:
    """Serialize complex values for DataFrame storage.

    Args:
        value: Value to serialize
        metric_name: Name of metric (for logging)

    Returns:
        Serialized value: JSON string for dict/list, str() for other complex types,
        or the value itself for scalars
    """
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value)
        except TypeError as e:
            logger.warning(
                f"Metric '{metric_name}' produced a complex type that could not be "
                f"JSON serialized: {e}. Storing as string representation."
            )
            return str(value)
    elif not isinstance(value, (str, int, float, bool, type(None))):
        logger.warning(
            f"Metric '{metric_name}' produced a non-scalar type: {type(value)}. "
            f"Storing as string representation."
        )
        return str(value)
    return value
