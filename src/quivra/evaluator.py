# --- src/quivra/evaluator.py ---

import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Executor, as_completed
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple, Union
from typing import List as TypingList

import polars as pl

from .cancellation import CancellationToken
from .config import AnalysisTask, ColumnMetricRule, MetricSpec, ThresholdRule
from .config.utils import parse_metric_spec
from .errors import ExitCode, MetricError
from .metric_result import MetricResult
from .progress import ProgressCallback
from .registry import metrics as get_metric_funcs
from .timeout import NullTimeoutContext, TimeoutContext

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ThresholdViolation:
    metric: str
    column: str | None
    value: float
    threshold_type: str  # "min" | "max"
    threshold: float


def _coerce_numeric_value(value: Any) -> float | None:
    if value is None:
        return None

    # Errors are propagated as strings like "ERROR: ..."
    if isinstance(value, str):
        if value.startswith("ERROR:"):
            return None
        # Sometimes values may be JSON-serialized numbers.
        try:
            parsed = json.loads(value)
            if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
                return float(parsed)
        except Exception:
            pass
        try:
            return float(value)
        except Exception:
            return None

    if isinstance(value, bool):
        return None

    if isinstance(value, (int, float)):
        return float(value)

    return None


def check_thresholds(
    results: list[dict[str, Any]],
    thresholds: dict[str, ThresholdRule],
    column_thresholds: dict[str, dict[str, ThresholdRule]],
) -> list[ThresholdViolation]:
    violations: list[ThresholdViolation] = []

    for row in results:
        metric_name = row.get("metric")
        if not isinstance(metric_name, str) or not metric_name:
            continue

        column_name = row.get("column")
        if not isinstance(column_name, str):
            column_name = None

        rule: ThresholdRule | None = None
        if column_name and column_name in column_thresholds:
            rule = column_thresholds[column_name].get(metric_name)
        if rule is None:
            rule = thresholds.get(metric_name)
        if rule is None:
            continue

        numeric_value = _coerce_numeric_value(row.get("value"))
        if numeric_value is None:
            continue

        if rule.eq is not None and numeric_value != rule.eq:
            violations.append(
                ThresholdViolation(
                    metric=metric_name,
                    column=column_name,
                    value=numeric_value,
                    threshold_type="eq",
                    threshold=rule.eq,
                )
            )
        if rule.min is not None and numeric_value < rule.min:
            violations.append(
                ThresholdViolation(
                    metric=metric_name,
                    column=column_name,
                    value=numeric_value,
                    threshold_type="min",
                    threshold=rule.min,
                )
            )
        if rule.max is not None and numeric_value > rule.max:
            violations.append(
                ThresholdViolation(
                    metric=metric_name,
                    column=column_name,
                    value=numeric_value,
                    threshold_type="max",
                    threshold=rule.max,
                )
            )

    return violations


def _metrics_for_col(
    col_name: str, rules: list[ColumnMetricRule], default_metrics: list[MetricSpec]
) -> list[tuple[str, dict[str, Any]]]:
    """
    Determines the list of (metric_name, parameters) tuples to apply to a column.
    Parses MetricSpec objects (str or ParameterizedMetric) into tuples.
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
                    f"Column '{col_name}' matched rule with pattern '{pattern_str}'. "
                    f"Applying {len(rule.metrics)} metric(s)."
                )
                # Parse MetricSpecs into (name, params) tuples
                return [parse_metric_spec(spec) for spec in rule.metrics]
    logger.debug(
        f"Column '{col_name}' did not match any specific rule. "
        f"Applying {len(default_metrics)} default metric(s)."
    )
    # Parse default metrics into (name, params) tuples
    return [parse_metric_spec(spec) for spec in default_metrics]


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
    metric_fn: Callable[..., Any],
    data_input: pl.LazyFrame | tuple[pl.LazyFrame, pl.Series],
    parameters: dict[str, Any],
    task_name: str,
    column_name: str | None = None,
    is_predictor_target_metric: bool = False,
    references: dict[str, pl.LazyFrame] | None = None,
) -> tuple[MetricResult, float]:
    """
    Applies a single metric function to the given data_input with parameters.
    Parameters are passed as **kwargs to the metric function.
    If the metric accepts a 'references' parameter, it will be injected.

    Returns:
        Tuple of (MetricResult, duration_ms) where duration_ms is the execution time in milliseconds.
    """
    log_context_parts = [f"AnalysisTask '{task_name}'", f"Metric '{metric_name}'"]
    if column_name:
        log_context_parts.insert(1, f"Column '{column_name}'")
    log_context = ", ".join(log_context_parts)

    # Check if metric accepts 'references' parameter via signature inspection
    import inspect

    sig = inspect.signature(metric_fn)
    accepts_references = "references" in sig.parameters

    # Build kwargs for metric call
    call_kwargs = parameters.copy()
    if accepts_references and references is not None:
        call_kwargs["references"] = references
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "%s: Injecting references with %d tables: %s",
                log_context,
                len(references),
                list(references.keys()),
            )

    # Log parameters if any (only when debug is enabled)
    if logger.isEnabledFor(logging.DEBUG):
        if parameters:
            logger.debug("%s: Executing with parameters: %s", log_context, parameters)
        else:
            logger.debug("%s: Executing.", log_context)

    start_time = time.perf_counter()
    try:
        if is_predictor_target_metric and isinstance(data_input, tuple):
            result = metric_fn(
                data_input[0], data_input[1], **call_kwargs
            )  # For predictor_target_correlation
        elif isinstance(data_input, pl.LazyFrame):
            result = metric_fn(data_input, **call_kwargs)  # For most other strategies
        else:
            logger.error(
                f"{log_context}: Invalid data_input type '{type(data_input)}' for metric execution."
            )
            duration_ms = (time.perf_counter() - start_time) * 1000
            return MetricResult(
                value=None,
                error="Internal evaluator error - invalid data provided to metric",
            ), duration_ms

        if logger.isEnabledFor(logging.DEBUG):
            logger.debug("%s: Succeeded.", log_context)
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult.from_legacy(result), duration_ms
    except TypeError as e:
        # Check if error is due to unexpected kwargs (backward compatibility)
        if "unexpected keyword argument" in str(e) and parameters:
            logger.warning(
                f"{log_context}: Metric doesn't accept parameters. "
                f"Retrying without parameters for backward compatibility."
            )
            # Retry without parameters
            try:
                if is_predictor_target_metric and isinstance(data_input, tuple):
                    result = metric_fn(data_input[0], data_input[1])
                else:
                    result = metric_fn(data_input)
                duration_ms = (time.perf_counter() - start_time) * 1000
                return MetricResult.from_legacy(result), duration_ms
            except Exception as retry_e:
                logger.error(
                    f"{log_context}: Failed even without parameters: {retry_e}",
                    exc_info=True,
                )
                duration_ms = (time.perf_counter() - start_time) * 1000
                return MetricResult(
                    value=None, error=f"{type(retry_e).__name__}: {retry_e}"
                ), duration_ms
        # Re-raise if not a parameter issue
        logger.error(
            f"{log_context}: TypeError during metric execution: {e}",
            exc_info=True,
        )
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(value=None, error=f"TypeError: {e}"), duration_ms
    except MetricError as me:  # Raised by the registry's wrapper
        err_msg = (
            me.args[0] if me.args else "Metric execution failed (unknown MetricError)."
        )
        # Backward-compatibility: if kwargs caused a failure, retry without them.
        if parameters and "unexpected keyword argument" in str(err_msg):
            logger.warning(
                f"{log_context}: Metric failed with unexpected kwargs. Retrying without parameters."
            )
            try:
                if is_predictor_target_metric and isinstance(data_input, tuple):
                    result = metric_fn(data_input[0], data_input[1])
                elif isinstance(data_input, pl.LazyFrame):
                    result = metric_fn(data_input)
                else:
                    # Should be unreachable given the outer try block checks, but safe
                    result = None
                duration_ms = (time.perf_counter() - start_time) * 1000
                return MetricResult.from_legacy(result), duration_ms
            except Exception as retry_e:
                logger.error(
                    f"{log_context}: Retry without parameters failed: {retry_e}",
                    exc_info=True,
                )
                duration_ms = (time.perf_counter() - start_time) * 1000
                return MetricResult(
                    value=None, error=f"{type(retry_e).__name__}: {retry_e}"
                ), duration_ms

        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(
            value=None, error=str(err_msg)
        ), duration_ms  # Already logged by registry, just return message
    except Exception as e:
        logger.error(
            f"{log_context}: Unexpected error during metric application: {e}",
            exc_info=True,
        )
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(
            value=None, error=f"Unexpected evaluator error - {type(e).__name__}: {e}"
        ), duration_ms


def _process_metric_result(
    metric_name: str, task_name: str, result: MetricResult
) -> dict[str, Any]:
    """
    Extracts value and details from MetricResult.
    Returns a dict with 'value' and optionally 'details' and 'error'.
    """
    output: dict[str, Any] = {}

    if result.error:
        # Backward compatibility: value starts with "ERROR:"
        output["value"] = f"ERROR: {result.error}"
        output["error"] = result.error
    else:
        output["value"] = _serialize_metric_value(metric_name, task_name, result.value)

    if result.details:
        output["details"] = result.details

    return output


# --- Evaluation Logic for different Data View Strategies ---


def _evaluate_slice_aggregate(
    slice_lf: pl.LazyFrame,
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    references: dict[str, pl.LazyFrame] | None = None,
) -> list[dict[str, Any]]:
    """Evaluates metrics for the 'slice_aggregate' strategy."""
    results: list[dict[str, Any]] = []
    if not task_config.default_metrics:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (slice_aggregate): No default_metrics defined. Skipping slice."
        )
        return results

    # Parse metrics into (name, params) tuples
    metrics_with_params = [
        parse_metric_spec(spec) for spec in task_config.default_metrics
    ]

    for m_name, params in metrics_with_params:
        metric_fn = get_metric_funcs([m_name])[0]
        metric_result, duration_ms = _apply_metric_and_get_value(
            m_name, metric_fn, slice_lf, params, task_config.name, references=references
        )
        processed_result = _process_metric_result(
            m_name, task_config.name, metric_result
        )
        results.append(
            {
                **meta_info,
                "column": meta_info.get("column_range_applied", "N/A_SLICE_AGGREGATE"),
                "metric": m_name,
                "duration_ms": round(duration_ms, 3),
                **processed_result,
            }
        )
    return results


def _evaluate_iterative_column_metrics(  # Covers column_global, grouped_column_iterative, slice_column_iterative
    slice_lf: pl.LazyFrame,
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    references: dict[str, pl.LazyFrame] | None = None,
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
        # Returns list[tuple[str, dict]]
        metrics_with_params = _metrics_for_col(
            col_name, task_config.column_metrics, task_config.default_metrics
        )
        if not metrics_with_params:
            logger.debug(
                f"AnalysisTask '{task_config.name}', Column '{col_name}': No metrics to apply. Skipping."
            )
            continue

        for m_name, params in metrics_with_params:
            metric_fn = get_metric_funcs([m_name])[0]
            col_specific_lf = slice_lf.select(
                col_name
            )  # Metric operates on single-column frame
            metric_result, duration_ms = _apply_metric_and_get_value(
                m_name,
                metric_fn,
                col_specific_lf,
                params,
                task_config.name,
                col_name,
                references=references,
            )
            processed_result = _process_metric_result(
                m_name, task_config.name, metric_result
            )
            results.append(
                {
                    **meta_info,
                    "column": col_name,
                    "metric": m_name,
                    "duration_ms": round(duration_ms, 3),
                    **processed_result,
                }
            )
    return results


def _evaluate_predictor_target(
    data_slice_tuple: tuple[pl.LazyFrame, pl.Series],  # (X_lazy, y_series)
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    references: dict[str, pl.LazyFrame] | None = None,
) -> list[dict[str, Any]]:
    """Evaluates metrics for the 'predictor_target_correlation' strategy."""
    results: list[dict[str, Any]] = []
    if not task_config.default_metrics:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (predictor_target_correlation): No default_metrics. Skipping."
        )
        return results

    # Parse metrics into (name, params) tuples
    metrics_with_params = [
        parse_metric_spec(spec) for spec in task_config.default_metrics
    ]

    for m_name, params in metrics_with_params:
        metric_fn = get_metric_funcs([m_name])[0]
        metric_result, duration_ms = _apply_metric_and_get_value(
            m_name,
            metric_fn,
            data_slice_tuple,
            params,
            task_config.name,
            is_predictor_target_metric=True,
            references=references,
        )
        processed_result = _process_metric_result(
            m_name, task_config.name, metric_result
        )
        results.append(
            {
                **meta_info,
                "column": meta_info.get("target_column"),  # From strategy's meta_info
                "metric": m_name,
                "duration_ms": round(duration_ms, 3),
                **processed_result,
            }
        )
    return results


# Dispatch table mapping scope name to its evaluation handler function
# The key is the strategy_name (e.g., "column_global")
EVALUATION_HANDLERS: dict[str, Callable[..., list[dict[str, Any]]]] = {
    "table": _evaluate_slice_aggregate,
    "each_column": _evaluate_iterative_column_metrics,
    "per_group": _evaluate_iterative_column_metrics,
    "column_range": _evaluate_iterative_column_metrics,
    "correlation": _evaluate_predictor_target,
    # Aliases
    "slice_aggregate": _evaluate_slice_aggregate,
    "column_global": _evaluate_iterative_column_metrics,
    "grouped_column_iterative": _evaluate_iterative_column_metrics,
    "slice_column_iterative": _evaluate_iterative_column_metrics,
    "predictor_target_correlation": _evaluate_predictor_target,
    "columns": _evaluate_iterative_column_metrics,
    "grouped": _evaluate_iterative_column_metrics,
    "aggregate": _evaluate_slice_aggregate,
    "windowed": _evaluate_iterative_column_metrics,
}


def _process_slice_safe(
    data_slice: Any,
    meta_info: dict[str, Any],
    task_config: AnalysisTask,
    references_dict: dict[str, pl.LazyFrame] | None,
) -> list[dict[str, Any]]:
    results = []

    # --- Check for and skip empty data slices ---
    is_slice_empty = False
    try:
        if isinstance(data_slice, pl.LazyFrame):
            slice_schema = data_slice.collect_schema()
            # Use select(pl.len()) instead of limit(1).collect().is_empty() for efficiency
            is_slice_empty = (
                not slice_schema.names()
                or data_slice.select(pl.len()).collect().item() == 0
            )
        elif (
            isinstance(data_slice, tuple)
            and task_config.scope == "predictor_target_correlation"
        ):
            X_lazy, y_series = data_slice
            x_schema = X_lazy.collect_schema()
            # Use select(pl.len()) instead of limit(1).collect().is_empty() for efficiency
            is_slice_empty = (
                not x_schema.names()
                or X_lazy.select(pl.len()).collect().item() == 0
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
        return []
    # -------------------------------------------

    scope_name = task_config.scope
    evaluation_func = EVALUATION_HANDLERS.get(scope_name)
    if not evaluation_func:
        logger.error(
            f"AnalysisTask '{task_config.name}': No evaluation handler for scope '{scope_name}'. Skipping slice."
        )
        return [
            {
                **meta_info,
                "metric": "EVALUATOR_SETUP_ERROR",
                "value": _serialize_metric_value(
                    "EVALUATOR_SETUP_ERROR",
                    task_config.name,
                    f"No handler for scope '{task_config.scope}'",
                ),
                "column": meta_info.get("column"),
            }
        ]

    try:
        slice_results = evaluation_func(
            data_slice, task_config, meta_info, references_dict
        )
        results.extend(slice_results)
    except Exception as e:
        logger.error(
            f"AnalysisTask '{task_config.name}', scope '{task_config.scope}': "
            f"Unexpected error during slice evaluation: {e}",
            exc_info=True,
        )
        results.append(
            {
                **meta_info,
                "metric": "SLICE_EVALUATION_ERROR",
                "value": _serialize_metric_value(
                    "SLICE_EVALUATION_ERROR",
                    task_config.name,
                    f"Error in '{task_config.scope}' handler: {type(e).__name__} - {e}",
                ),
                "column": meta_info.get("column"),
            }
        )

    return results


def yield_analysis_task_results(
    task_config: AnalysisTask,
    scope_iterator: Iterator[tuple[Any, dict[str, Any]]],
    data_sources_cache: dict[str, pl.LazyFrame] | None = None,
    *,
    cancellation_token: CancellationToken | None = None,
    on_progress: ProgressCallback | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
    executor: Executor | None = None,
) -> Iterator[dict[str, Any]]:
    """
    Yields results for a single AnalysisTask by iterating through data slices.

    Args:
        task_config: The analysis task configuration
        scope_strategy_iterator: Iterator yielding (data_slice, meta_info) tuples
        data_sources_cache: Optional dict of all loaded data sources for cross-table metrics
        cancellation_token: Optional token to check for cancellation requests
        on_progress: Optional callback for progress updates (current, total)
        timeout_ctx: Optional timeout context for time-limiting the operation
        executor: Optional executor for parallel slice processing
    """
    # Build references dict from task config if needed
    references_dict: dict[str, pl.LazyFrame] | None = None
    if task_config.references and data_sources_cache:
        references_dict = {
            alias: data_sources_cache[source_name]
            for alias, source_name in task_config.references.items()
            if source_name in data_sources_cache
        }

    logger.info(
        f"Running AnalysisTask '{task_config.name}' (DataSource: '{task_config.data_source_name}', Scope: '{task_config.scope}')"
    )

    processed_slices_count = 0

    if executor:
        futures = []
        # Iterate to submit tasks
        for data_slice, meta_info in scope_iterator:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            futures.append(
                executor.submit(
                    _process_slice_safe,
                    data_slice,
                    meta_info,
                    task_config,
                    references_dict,
                )
            )

        for future in as_completed(futures):
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            processed_slices_count += 1
            if on_progress:
                on_progress(processed_slices_count, len(futures))

            try:
                results = future.result()
                yield from results
            except Exception as e:
                logger.error(
                    f"AnalysisTask '{task_config.name}': Unexpected error in parallel execution: {e}",
                    exc_info=True,
                )

    else:
        for data_slice, meta_info in scope_iterator:
            # --- Check for cancellation ---
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()

            # --- Check for timeout ---
            if timeout_ctx is not None:
                timeout_ctx.check()

            processed_slices_count += 1

            # --- Report progress if callback provided ---
            if on_progress is not None:
                # Note: total is unknown when using an iterator, pass -1 to signal that
                on_progress(processed_slices_count, -1)

            logger.debug(
                f"AnalysisTask '{task_config.name}': Processing slice {processed_slices_count} with meta: {meta_info}"
            )

            yield from _process_slice_safe(
                data_slice, meta_info, task_config, references_dict
            )

    if processed_slices_count == 0:
        logger.warning(
            f"AnalysisTask '{task_config.name}': Scope strategy iterator yielded no data slices."
        )


def run_analysis_task(
    task_config: AnalysisTask,  # Renamed from est
    # input_data_context is primarily for logging or context if needed at this top level.
    # The actual data slices come from view_strategy_iterator.
    input_data_context: pl.LazyFrame,
    scope_iterator: Iterator[tuple[Any, dict[str, Any]]],
    data_sources_cache: dict[str, pl.LazyFrame] | None = None,
    *,
    cancellation_token: CancellationToken | None = None,
    on_progress: ProgressCallback | None = None,
    timeout_ctx: TimeoutContext | NullTimeoutContext | None = None,
    executor: Executor | None = None,
) -> tuple[list[dict[str, Any]], int, list[ThresholdViolation]]:
    """
    Runs a single AnalysisTask by iterating through data slices (from scope_strategy_iterator)
    and applying metrics using a dispatch mechanism based on the task's scope.

    Args:
        task_config: The analysis task configuration
        input_data_context: Primary LazyFrame (for logging/context)
        scope_strategy_iterator: Iterator yielding (data_slice, meta_info) tuples
        data_sources_cache: Optional dict of all loaded data sources
        cancellation_token: Optional token to check for cancellation requests
        on_progress: Optional callback for progress updates (current, total)
        timeout_ctx: Optional timeout context for time-limiting the operation
        executor: Optional executor for parallel slice processing

    Returns:
        Tuple of (results_list, exit_code, violations) where exit_code is:
        - ExitCode.SUCCESS if all metrics succeeded
        - ExitCode.METRIC_ERROR if any metric execution errors occurred
        - ExitCode.THRESHOLD_VIOLATION if thresholds are violated
    """
    all_task_results: list[dict[str, Any]] = []
    has_metric_errors = False

    for result in yield_analysis_task_results(
        task_config,
        scope_iterator,
        data_sources_cache,
        cancellation_token=cancellation_token,
        on_progress=on_progress,
        timeout_ctx=timeout_ctx,
        executor=executor,
    ):
        value_str = str(result.get("value", ""))
        if value_str.startswith("ERROR:") or result.get("metric") in (
            "EVALUATOR_SETUP_ERROR",
            "SLICE_EVALUATION_ERROR",
        ):
            has_metric_errors = True
        all_task_results.append(result)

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

    return all_task_results, exit_code, violations
