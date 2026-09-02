"""Processing utilities for metric results."""

import json
from typing import Any, cast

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
        DataFrame with columns: task_name, dataset, metric, column, value, and
        optionally details, error, plus any metadata fields.

    Examples:
        >>> from heldtospec.metric_result import MetricResult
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

        # Serialise every remaining complex field, not just `value`.
        #
        # `evaluator._process_metric_result` already unpacks a MetricResult, so
        # records arriving here have a scalar `value` and take the branch above
        # - and it sets `output["details"] = json_safe(result.details)`, which
        # returns a **dict**. That dict went straight into Polars as a Struct,
        # and `--format csv` then failed outright on any metric with details:
        #
        #   details  Struct({'numeric_looking': Int64, 'checked': Int64, ...})
        #   polars.exceptions.ComputeError: CSV format does not support nested data
        #   heldtospec.errors.ConfigError: Failed to write output: CSV format does not
        #       support nested data
        #
        # `MetricResult.to_output_row()` - the path the tests exercise - JSON
        # encodes details, so the two producers disagreed and only the tested
        # one was correct. See IC-80 for aligning the evaluator; serialising
        # here is the boundary guard that makes any field safe for any format.
        metric_label = result.get("metric", "unknown")
        for key, field in list(row.items()):
            if key == "value":
                continue
            if isinstance(field, (dict, list)):
                row[key] = _serialize_value(field, metric_label)

        processed_rows.append(row)

    # Create DataFrame
    df = pl.DataFrame(processed_rows)

    # Ensure proper column ordering if all columns exist
    desired_order = ["task_name", "dataset", "metric", "column", "value"]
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

    # Reorder DataFrame. This used to `select` twice - once guarded, once in
    # the return - which was dead work either way.
    if columns_order:
        logger.debug(f"Reordering output columns to: {columns_order}")
        df = df.select(columns_order)

    return df


def results_with_status(result: Any) -> pl.DataFrame:
    """`result.results` plus the pass/fail that json already reports per row.

    The metrics frame carries what each metric measured and nothing about
    whether it satisfied its threshold, so a csv or parquet written from a
    failing run was byte-identical to one written from a passing run - the
    same eight columns, the same 25.0, differing only in `duration_ms`:

        r.csv  failing: ...,regex_match,code,25.0,...,3.381
        r.csv  passing: ...,regex_match,code,25.0,...,2.924

    An artifact that cannot express failure is the one thing a validation
    tool's output must be able to do. junit and json both could - json's
    `records` carry `"status": "failed"` for exactly these rows - so the
    information existed and simply never reached the tabular writers.

    Built through `api.build_metric_records`, the same function behind
    `ValidationResult.records`, because a second implementation of "did this
    row violate its threshold" is a second implementation that can disagree
    with the first. It yields one entry per frame row, in order, so the
    alignment holds by construction.
    """
    frame = result.results
    if frame.is_empty() or "status" in frame.columns:
        return cast(pl.DataFrame, frame)

    from ..api import build_metric_records

    records = build_metric_records(frame, getattr(result, "violations", []) or [])
    statuses = [record.get("status") for record in records]
    if len(statuses) != frame.height:  # pragma: no cover - defensive
        logger.warning(
            "Cannot label results with pass/fail: %d records for %d rows.",
            len(statuses),
            frame.height,
        )
        return cast(pl.DataFrame, frame)

    return cast(
        pl.DataFrame,
        frame.with_columns(pl.Series("status", statuses, dtype=pl.String)),
    )


def sampling_notice(result: Any) -> str | None:
    """One line saying only part of the data was read, or None if it was all.

    Every notification surface announced a sampled run exactly like a full one -
    "✅ All checks passed" for a gate that read 1% of the rows. The JSON
    envelope, the terminal summary, the history database and the junit report
    all state it now (findings 453, 454); Slack, Teams and email are the
    surfaces where the claim reaches people who never see any of those.

    Shared rather than written four times: finding 447 was four renderers each
    dropping the same field, and four copies of a sentence drift apart the same
    way.
    """
    sampling = (getattr(result, "metadata", None) or {}).get("sampling")
    if not sampling:
        return None

    run = sampling.get("run") or {}
    if run:
        return (
            f"Sampled run: {run.get('strategy')}, {run.get('size')} rows. "
            "These checks did not read the whole dataset."
        )
    sources = ", ".join(sorted(sampling.get("sources") or {}))
    return f"Sampled sources: {sources}. These checks did not read the whole dataset."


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
