# --- src/quivra/evaluator.py ---

import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple, Union
from typing import List as TypingList

import polars as pl

from .config import AnalysisTask, ColumnMetricRule, ThresholdRule
from .errors import ExitCode, MetricError
from .log import logger
from .registry import metrics as get_metric_funcs


def _metrics_for_col(
    col_name: str, rules: list[ColumnMetricRule], default_metrics: list[str]
) -> list[str]:
    """
    Determines the list of metric names to apply to a given column based on rules.
    The first rule that matches the column name will have its metrics returned.
    If no rules match, the default_metrics are returned.
    """
    for rule in rules:
        for pattern_str in rule.cols:
            is_match = False
            try:
                if re.search(
                    r"[.^$*+?{}\[\]\\|()]", pattern_str
                ):  # Heuristic for regex
                    if re.fullmatch(pattern_str, col_name):
                        is_match = True
                elif pattern_str == col_name:  # Literal match
                    is_match = True
            except re.error as re_err:
                logger.error(
                    f"Invalid regex pattern '{pattern_str}' found in column_metrics rule. Skipping pattern. Error: {re_err}"
                )
                continue

            if is_match:
                logger.debug(
                    f"Column '{col_name}' matched rule with pattern '{pattern_str}'. Applying metrics: {rule.metrics}"
                )
                return rule.metrics
    logger.debug(
        f"Column '{col_name}' did not match any specific rule. Applying default metrics: {default_metrics}"
    )
    return default_metrics


def _serialize_metric_value(metric_name: str, task_name: str, value: Any) -> Any:
    """
    Serializes complex metric values (dict, list) to JSON strings for robust DataFrame creation.
    Other scalar types (str, int, float, bool, None) are returned as is.
    Warns and converts other non-scalar types to their string representation.
    """
    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value)
        except TypeError as e:
            logger.error(
                f"Metric '{metric_name}' for AnalysisTask '{task_name}' produced a complex type "
                f"(dict/list) that could not be JSON serialized: {e}. Storing as string representation."
            )
            return str(value)  # Fallback to string representation
    elif not isinstance(value, (str, int, float, bool, type(None))):
        logger.warning(
            f"Metric '{metric_name}' for AnalysisTask '{task_name}' produced an unusual non-scalar, "
            f"non-JSON-serializable type: {type(value)}. Storing as string representation."
        )
        return str(value)  # Fallback for other complex types
    return value  # Return scalars as is


def _apply_metric_and_get_value(
    metric_name: str,
    metric_fn: Callable,
    data_input: pl.LazyFrame | tuple[pl.LazyFrame, pl.Series],
    task_name: str,
    column_name: str | None = None,
    is_predictor_target_metric: bool = False,
) -> Any:
    """
    Applies a single metric function to the given data_input and handles execution errors.
    Returns the metric's output or an error string.
    """
    log_context_parts = [f"AnalysisTask '{task_name}'", f"Metric '{metric_name}'"]
    if column_name:
        log_context_parts.insert(1, f"Column '{column_name}'")
    log_context = ", ".join(log_context_parts)

    try:
        logger.debug(f"{log_context}: Executing.")
        if is_predictor_target_metric and isinstance(data_input, tuple):
            result = metric_fn(
                data_input[0], data_input[1]
            )  # For predictor_target_correlation
        elif isinstance(data_input, pl.LazyFrame):
            result = metric_fn(data_input)  # For most other strategies
        else:
            logger.error(
                f"{log_context}: Invalid data_input type '{type(data_input)}' for metric execution."
            )
            return "ERROR: Internal evaluator error - invalid data provided to metric"

        logger.debug(f"{log_context}: Succeeded.")
        return result
    except MetricError as me:  # Raised by the registry's wrapper
        err_msg = (
            me.args[0] if me.args else "Metric execution failed (unknown MetricError)."
        )
        return f"ERROR: {err_msg}"  # Already logged by registry, just return message
    except Exception as e:
        logger.error(
            f"{log_context}: Unexpected error during metric application: {e}",
            exc_info=True,
        )
        return f"ERROR: Unexpected evaluator error - {type(e).__name__}: {e}"


# --- Evaluation Logic for different Data View Strategies ---


def _evaluate_slice_aggregate(
    slice_lf: pl.LazyFrame, task_config: AnalysisTask, meta_info: dict[str, Any]
) -> list[dict[str, Any]]:
    """Evaluates metrics for the 'slice_aggregate' strategy."""
    results: list[dict[str, Any]] = []
    if not task_config.default_metrics:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (slice_aggregate): No default_metrics defined. Skipping slice."
        )
        return results

    for m_name in task_config.default_metrics:
        metric_fn = get_metric_funcs([m_name])[0]
        raw_value = _apply_metric_and_get_value(
            m_name, metric_fn, slice_lf, task_config.name
        )
        serialized_value = _serialize_metric_value(m_name, task_config.name, raw_value)
        results.append(
            {
                **meta_info,
                "column": meta_info.get("column_range_applied", "N/A_SLICE_AGGREGATE"),
                "metric": m_name,
                "value": serialized_value,
            }
        )
    return results


def _evaluate_iterative_column_metrics(  # Covers column_global, grouped_column_iterative, slice_column_iterative
    slice_lf: pl.LazyFrame, task_config: AnalysisTask, meta_info: dict[str, Any]
) -> list[dict[str, Any]]:
    """
    Evaluates metrics for strategies that apply metrics to individual columns within a slice.
    This includes 'column_global', 'grouped_column_iterative', and 'slice_column_iterative'.
    """
    results: list[dict[str, Any]] = []
    current_cols = slice_lf.collect_schema().names()
    if not current_cols:
        logger.warning(
            f"AnalysisTask '{task_config.name}', meta: {meta_info}: Slice has no columns. Skipping."
        )
        return results

    for col_name in current_cols:
        metric_names_for_col = _metrics_for_col(
            col_name, task_config.column_metrics, task_config.default_metrics
        )
        if not metric_names_for_col:
            logger.debug(
                f"AnalysisTask '{task_config.name}', Column '{col_name}': No metrics to apply. Skipping."
            )
            continue

        for m_name in metric_names_for_col:
            metric_fn = get_metric_funcs([m_name])[0]
            col_specific_lf = slice_lf.select(
                col_name
            )  # Metric operates on single-column frame
            raw_value = _apply_metric_and_get_value(
                m_name, metric_fn, col_specific_lf, task_config.name, col_name
            )
            serialized_value = _serialize_metric_value(
                m_name, task_config.name, raw_value
            )
            results.append(
                {
                    **meta_info,
                    "column": col_name,
                    "metric": m_name,
                    "value": serialized_value,
                }
            )
    return results


def _evaluate_predictor_target(
    data_slice_tuple: tuple[pl.LazyFrame, pl.Series],  # (X_lazy, y_series)
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
) -> list[dict[str, Any]]:
    """Evaluates metrics for the 'predictor_target_correlation' strategy."""
    results: list[dict[str, Any]] = []
    if not task_config.default_metrics:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (predictor_target_correlation): No default_metrics. Skipping."
        )
        return results

    for m_name in task_config.default_metrics:
        metric_fn = get_metric_funcs([m_name])[0]
        raw_value = _apply_metric_and_get_value(
            m_name,
            metric_fn,
            data_slice_tuple,
            task_config.name,
            is_predictor_target_metric=True,
        )
        serialized_value = _serialize_metric_value(m_name, task_config.name, raw_value)
        results.append(
            {
                **meta_info,
                "column": meta_info.get("target_column"),  # From strategy's meta_info
                "metric": m_name,
                "value": serialized_value,
            }
        )
    return results


# Dispatch table mapping data_view_strategy name to its evaluation handler function
# The key is the strategy_name (e.g., "column_global")
EVALUATION_HANDLERS: dict[str, Callable[..., list[dict[str, Any]]]] = {
    "slice_aggregate": _evaluate_slice_aggregate,
    "column_global": _evaluate_iterative_column_metrics,
    "grouped_column_iterative": _evaluate_iterative_column_metrics,
    "slice_column_iterative": _evaluate_iterative_column_metrics,
    "predictor_target_correlation": _evaluate_predictor_target,
}


def run_analysis_task(
    task_config: AnalysisTask,  # Renamed from est
    # input_data_context is primarily for logging or context if needed at this top level.
    # The actual data slices come from view_strategy_iterator.
    input_data_context: pl.LazyFrame,
    view_strategy_iterator: Iterator[tuple[Any, dict[str, Any]]],
) -> tuple[list[dict[str, Any]], int]:
    """
    Runs a single AnalysisTask by iterating through data slices (from view_strategy_iterator)
    and applying metrics using a dispatch mechanism based on the task's data_view_strategy.

    Returns:
        Tuple of (results_list, exit_code) where exit_code is:
        - ExitCode.SUCCESS if all metrics succeeded
        - ExitCode.METRIC_ERROR if any metric execution errors occurred
        - ExitCode.THRESHOLD_VIOLATION if thresholds are violated (future implementation)
    """
    all_task_results: list[dict[str, Any]] = []
    has_metric_errors = False
    logger.info(
        f"Running AnalysisTask '{task_config.name}' (DataSource: '{task_config.data_source_name}', Strategy: '{task_config.data_view_strategy}')"
    )

    processed_slices_count = 0
    for data_slice, meta_info in view_strategy_iterator:
        processed_slices_count += 1
        logger.debug(
            f"AnalysisTask '{task_config.name}': Processing slice {processed_slices_count} with meta: {meta_info}"
        )

        # --- Check for and skip empty data slices ---
        is_slice_empty = False
        try:
            if isinstance(data_slice, pl.LazyFrame):
                slice_schema = data_slice.collect_schema()
                is_slice_empty = (
                    not slice_schema.names() or data_slice.limit(1).collect().is_empty()
                )
            elif (
                isinstance(data_slice, tuple)
                and task_config.data_view_strategy == "predictor_target_correlation"
            ):
                X_lazy, y_series = data_slice
                x_schema = X_lazy.collect_schema()
                is_slice_empty = (
                    not x_schema.names()
                    or X_lazy.limit(1).collect().is_empty()
                    or y_series.is_empty()
                )
            else:  # Should not happen with current strategies
                logger.warning(
                    f"AnalysisTask '{task_config.name}': Unknown data_slice type '{type(data_slice)}'. Assuming not empty."
                )
        except Exception as e:
            logger.warning(
                f"AnalysisTask '{task_config.name}', meta: {meta_info}: Error checking if slice is empty: {e}. Proceeding.",
                exc_info=True,
            )

        if is_slice_empty:
            logger.warning(
                f"AnalysisTask '{task_config.name}', meta: {meta_info}: Skipping empty data slice."
            )
            continue
        # -------------------------------------------

        evaluation_func = EVALUATION_HANDLERS.get(task_config.data_view_strategy)
        if not evaluation_func:
            logger.error(
                f"AnalysisTask '{task_config.name}': No evaluation handler for strategy '{task_config.data_view_strategy}'. Skipping slice."
            )
            has_metric_errors = True
            all_task_results.append(
                {
                    **meta_info,
                    "metric": "EVALUATOR_SETUP_ERROR",
                    "value": _serialize_metric_value(
                        "EVALUATOR_SETUP_ERROR",
                        task_config.name,
                        f"No handler for strategy '{task_config.data_view_strategy}'",
                    ),
                    "column": meta_info.get("column"),
                }
            )
            continue

        try:
            slice_results = evaluation_func(data_slice, task_config, meta_info)
            # Check if any results contain errors
            for result in slice_results:
                value_str = str(result.get("value", ""))
                if value_str.startswith("ERROR:"):
                    has_metric_errors = True
            all_task_results.extend(slice_results)
        except Exception as e:
            logger.error(
                f"AnalysisTask '{task_config.name}', strategy '{task_config.data_view_strategy}': "
                f"Unexpected error during slice evaluation: {e}",
                exc_info=True,
            )
            has_metric_errors = True
            all_task_results.append(
                {
                    **meta_info,
                    "metric": "SLICE_EVALUATION_ERROR",
                    "value": _serialize_metric_value(
                        "SLICE_EVALUATION_ERROR",
                        task_config.name,
                        f"Error in '{task_config.data_view_strategy}' handler: {type(e).__name__} - {e}",
                    ),
                    "column": meta_info.get("column"),
                }
            )

    if processed_slices_count == 0:
        logger.warning(
            f"AnalysisTask '{task_config.name}': View strategy iterator yielded no data slices."
        )

    logger.info(
        f"AnalysisTask '{task_config.name}' evaluation finished. Generated {len(all_task_results)} result records."
    )

    # Determine exit code based on results
    exit_code = ExitCode.METRIC_ERROR if has_metric_errors else ExitCode.SUCCESS

    violations = check_thresholds(
        all_task_results, task_config.thresholds, task_config.column_thresholds
    )
    if violations:
        exit_code = ExitCode.THRESHOLD_VIOLATION
        for v in violations:
            logger.error(
                f"Threshold violation: {v.metric} on {v.column}: {v.value} {v.threshold_type} {v.threshold}"
            )

    return all_task_results, exit_code


@dataclass
class ThresholdViolation:
    metric: str
    column: str | None
    value: float
    threshold_type: str
    threshold: float


def check_thresholds(
    results: list[dict[str, Any]],
    thresholds: dict[str, ThresholdRule],
    column_thresholds: dict[str, dict[str, ThresholdRule]],
) -> list[ThresholdViolation]:
    """Check results against thresholds, return violations."""
    violations = []

    for row in results:
        metric_name = row.get("metric")
        value = row.get("value")
        column = row.get("column")

        if not metric_name or value is None:
            continue

        # Skip non-numeric values for threshold checks
        if not isinstance(value, (int, float)):
            continue

        # Check global threshold
        if metric_name in thresholds:
            rule = thresholds[metric_name]
            if rule.max is not None and value > rule.max:
                violations.append(
                    ThresholdViolation(
                        metric=metric_name,
                        column=column,
                        value=value,
                        threshold_type="max",
                        threshold=rule.max,
                    )
                )
            if rule.min is not None and value < rule.min:
                violations.append(
                    ThresholdViolation(
                        metric=metric_name,
                        column=column,
                        value=value,
                        threshold_type="min",
                        threshold=rule.min,
                    )
                )

        # Check column-specific threshold
        if column and column in column_thresholds:
            col_rules = column_thresholds[column]
            if metric_name in col_rules:
                rule = col_rules[metric_name]
                if rule.max is not None and value > rule.max:
                    violations.append(
                        ThresholdViolation(
                            metric=metric_name,
                            column=column,
                            value=value,
                            threshold_type="max",
                            threshold=rule.max,
                        )
                    )
                if rule.min is not None and value < rule.min:
                    violations.append(
                        ThresholdViolation(
                            metric=metric_name,
                            column=column,
                            value=value,
                            threshold_type="min",
                            threshold=rule.min,
                        )
                    )

    return violations
