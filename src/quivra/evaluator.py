# --- src/quivra/evaluator.py ---

import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Executor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

import polars as pl

from quivra.execution.runner import execute_metric
from quivra.validation.thresholds import (
    ThresholdViolation,
    apply_validators,
    check_thresholds,
)

from .cancellation import CancellationToken
from .capabilities import MetricInputMode
from .config import AnalysisTask, ColumnMetricRule, MetricSpec
from .config.utils import parse_metric_spec
from .errors import ExitCode, OperationCancelledError, TimeoutExpiredError
from .metric_result import MetricResult, json_safe
from .progress import ProgressCallback
from .registry import _reject_silent_nan, get_metric_metadata
from .registry import metrics as get_metric_funcs
from .timeout import NullTimeoutContext, TimeoutContext

logger = logging.getLogger(__name__)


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
            # allow_nan=False: json.dumps otherwise emits bare `Infinity`/`NaN`,
            # which Python's own loads() accepts but which is not valid JSON
            # (RFC 8259) - every other consumer (JS JSON.parse, jq, Go,
            # Postgres) rejects it. Metrics legitimately produce inf, e.g. an
            # anomaly score against a constant baseline.
            return json.dumps(value, allow_nan=False)
        except ValueError:
            # Out-of-range float somewhere in the structure - replace just the
            # offending values rather than degrading the whole thing to str().
            return json.dumps(json_safe(value))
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


def _process_metric_result(
    metric_name: str, task_name: str, result: MetricResult
) -> dict[str, Any]:
    """
    Extracts value and details from MetricResult.
    Returns a dict with 'value' and optionally 'details' and 'error'.
    """
    output: dict[str, Any] = {}

    # Every evaluation path funnels through here, which is the point: the
    # registry's `_reject_silent_nan` wraps `metric_callable`, so it covered the
    # individual path and *not* the batched one, where `_evaluate_batched_metrics`
    # builds `MetricResult(value=val)` straight from a Polars row.
    #
    # Batching is on by default, so the guard finding 435 installed was bypassed
    # in the default configuration. On a column mixing +inf and -inf,
    # `column_mean`, `column_sum` and `column_stddev` each returned NaN with no
    # error; the same config with `--no-batch-metrics` reported a metric error.
    # Exit 0 against exit 6, decided by an optimisation flag.
    #
    # Applying it here covers slice, iterative-column, predictor/target and
    # batched alike, and it is idempotent - a result already rejected has
    # `value=None` and an `error`, so a second pass does nothing.
    result = _reject_silent_nan(result, metric_name)

    if result.error:
        # Backward compatibility: value starts with "ERROR:"
        output["value"] = f"ERROR: {result.error}"
        output["error"] = result.error
    else:
        output["value"] = _serialize_metric_value(metric_name, task_name, result.value)

    if result.details:
        # Sanitise here too: details skipped _serialize_metric_value entirely
        # and reached the output writers as a raw dict, so a non-finite float
        # inside it produced a `details` string that no standard JSON parser
        # would accept.
        output["details"] = json_safe(result.details)

    return output


# --- Evaluation Logic for different Data View Strategies ---


def _evaluate_slice_aggregate(
    slice_lf: pl.LazyFrame,
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    references: dict[str, pl.LazyFrame] | None = None,
    streaming: bool = False,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """Evaluate configured slice metrics once for this slice."""
    return _evaluate_metric_specs_on_slice(
        slice_lf,
        task_config,
        meta_info,
        task_config.default_metrics,
        references=references,
        streaming=streaming,
        timeout_ctx=kwargs.get("timeout_ctx"),
        cancellation_token=kwargs.get("cancellation_token"),
    )


def _evaluate_metric_specs_on_slice(
    slice_lf: pl.LazyFrame,
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    metric_specs: list[MetricSpec],
    *,
    references: dict[str, pl.LazyFrame] | None = None,
    streaming: bool = False,
    timeout_ctx: Any = None,
    cancellation_token: Any = None,
) -> list[dict[str, Any]]:
    """Evaluate the supplied metric specs exactly once on a complete slice."""
    results: list[dict[str, Any]] = []
    if not metric_specs:
        logger.warning(
            f"AnalysisTask '{task_config.name}' (slice_aggregate): No default_metrics defined. Skipping slice."
        )
        return results

    # Parse metrics into (name, params) tuples
    metrics_with_params = [parse_metric_spec(spec) for spec in metric_specs]

    for m_name, params in metrics_with_params:
        # Polled here for the same reason as the column loop (findings 458-460).
        # `scope: table` yields a single slice, so the outer per-slice check
        # happens once, before any metric runs; a task listing several slow
        # metrics then had no checkpoint between them. The column handler was
        # given this and the slice handler was not, which left the two paths
        # disagreeing about whether a long task can be interrupted.
        if timeout_ctx is not None:
            timeout_ctx.check()
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()

        # Inject streaming param if enabled
        if streaming:
            params = params.copy()
            params["streaming"] = True

        metric_fn = get_metric_funcs([m_name])[0]
        metric_result, duration_ms = execute_metric(
            m_name, metric_fn, slice_lf, params, task_config.name, references=references
        )
        processed_result = _process_metric_result(
            m_name, task_config.name, metric_result
        )
        results.append(
            {
                **meta_info,
                "column": meta_info.get("column_range_applied"),
                "metric": m_name,
                "duration_ms": round(duration_ms, 3),
                **processed_result,
            }
        )
    return results


def _evaluate_batched_metrics(
    slice_lf: pl.LazyFrame,
    batch_items: list[tuple[str, str, dict[str, Any], pl.Expr, dict[str, Any]]],
    task_name: str,
    references: dict[str, pl.LazyFrame] | None = None,
) -> list[dict[str, Any]]:
    if not batch_items:
        return []

    aliased_exprs = []
    alias_map = {}

    for i, (_col, m_name, _params, expr, _meta) in enumerate(batch_items):
        alias = f"__batch_{i}_{m_name}"
        aliased_exprs.append(expr.alias(alias))
        alias_map[alias] = i

    results = []
    start_time = time.perf_counter()
    succeeded = False
    try:
        # Polars optimization: Vertical fusion of all expressions
        df_res = slice_lf.select(aliased_exprs).collect()
        duration_total = (time.perf_counter() - start_time) * 1000
        duration_per_metric = duration_total / len(batch_items)

        # Process results
        # df_res should have 1 row
        row = df_res.row(0)
        cols = df_res.columns

        for idx, col_alias in enumerate(cols):
            val = row[idx]
            original_idx = alias_map[col_alias]
            col_name, m_name, params, _, meta_info = batch_items[original_idx]

            metric_res = MetricResult(value=val)
            processed = _process_metric_result(m_name, task_name, metric_res)

            results.append(
                {
                    **meta_info,
                    "column": col_name,
                    "metric": m_name,
                    "duration_ms": round(duration_per_metric, 3),
                    **processed,
                }
            )
        succeeded = True
    except Exception as e:
        logger.warning(
            f"Batch execution failed for task '{task_name}': {e}. Fallback to individual execution."
        )

    if not succeeded:
        # Fallback to individual execution
        for col_name, m_name, params, _, meta_info in batch_items:
            metric_fn = get_metric_funcs([m_name])[0]
            col_specific_lf = slice_lf.select(col_name)
            metric_result, duration_ms = execute_metric(
                m_name,
                metric_fn,
                col_specific_lf,
                params,
                task_name,
                col_name,
                references=references,
            )
            processed_result = _process_metric_result(m_name, task_name, metric_result)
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


def _evaluate_iterative_column_metrics(  # Covers column_global, grouped_column_iterative, slice_column_iterative
    slice_lf: pl.LazyFrame,
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    references: dict[str, pl.LazyFrame] | None = None,
    streaming: bool = False,
    batch_metrics: bool = True,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    """
    Evaluates metrics for strategies that apply metrics to individual columns within a slice.
    This includes 'column_global', 'grouped_column_iterative', and 'slice_column_iterative'.
    """
    results: list[dict[str, Any]] = []
    slice_schema = slice_lf.collect_schema()
    current_cols = slice_schema.names()
    if not current_cols:
        logger.warning(
            f"AnalysisTask '{task_config.name}', meta: {meta_info}: Slice has no columns. Skipping."
        )
        return results

    batch_items: list[tuple[str, str, dict[str, Any], pl.Expr, dict[str, Any]]] = []

    # An iterative scope may carry both shapes. Slice metrics run once here;
    # column metrics continue through the column loop below.
    slice_specs = [
        spec
        for spec in task_config.default_metrics
        if get_metric_metadata(parse_metric_spec(spec)[0]).input_mode
        is MetricInputMode.SLICE
    ]
    if slice_specs:
        results.extend(
            _evaluate_metric_specs_on_slice(
                slice_lf,
                task_config,
                meta_info,
                slice_specs,
                references=references,
                streaming=streaming,
            )
        )

    timeout_ctx = kwargs.get("timeout_ctx")
    cancellation_token = kwargs.get("cancellation_token")

    for col_name in current_cols:
        # Poll here, not only between slices.
        #
        # The timeout is cooperative and the outer loop checks once per slice.
        # `each_column` yields a *single* slice and iterates the columns here,
        # so a config with one task had exactly one checkpoint - taken before
        # any work - and `--timeout` never fired however long the run took.
        # Measured on a 3M-row file, four metrics over eight columns:
        #
        #   six tasks,  --timeout 3  -> exit 8 at 4.99s   (fires)
        #   one task,   --timeout 3  -> exit 0 at 4.95s   (never fires)
        #
        # One task is an ordinary way to write a config, so "global pipeline
        # timeout" was not true for a large share of real usage.
        if timeout_ctx is not None:
            timeout_ctx.check()
        # Cancellation is polled in the same place and for the same reason. A
        # SIGINT during a one-task run printed "Requesting cancellation...",
        # then ran to completion and exited 0 - the tool said it was stopping,
        # did not stop, and reported success for a run the user interrupted.
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()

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
            if get_metric_metadata(m_name).input_mode is not MetricInputMode.COLUMN:
                # Planning rejects a non-column metric in an explicit column
                # rule. A slice metric from the default list has already run.
                continue
            # Inject streaming param if enabled
            if streaming:
                params = params.copy()
                params["streaming"] = True

            # Attempt to batch
            can_batch = False
            if batch_metrics:
                try:
                    metadata = get_metric_metadata(m_name)
                    if metadata.can_batch:
                        # Access the expression method from the wrapper (or underlying callable)
                        metric_callable = metadata.callable
                        if hasattr(metric_callable, "expression"):
                            # The dtype goes with the column name. Without
                            # it an expression cannot do what the direct call
                            # does: `column_max.__call__` refuses a
                            # non-numeric column and returns None, while
                            # `pl.col(c).max()` cheerfully returns 'gamma'.
                            # Every shipped `expression` takes `**params`, so
                            # one that does not want it ignores it; one that
                            # cannot accept it raises and is caught below,
                            # which just means no batching for that metric.
                            expr = metric_callable.expression(
                                col=col_name,
                                dtype=slice_schema.get(col_name),
                                **params,
                            )
                            if expr is not None:
                                batch_items.append(
                                    (col_name, m_name, params, expr, meta_info)
                                )
                                can_batch = True
                except Exception as e:
                    logger.debug(
                        f"Failed to set up batching for metric '{m_name}': {e}"
                    )

            if can_batch:
                continue

            metric_fn = get_metric_funcs([m_name])[0]
            col_specific_lf = slice_lf.select(
                col_name
            )  # Metric operates on single-column frame
            metric_result, duration_ms = execute_metric(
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

    # Process batch
    if batch_items:
        batch_results = _evaluate_batched_metrics(
            slice_lf, batch_items, task_config.name, references
        )
        results.extend(batch_results)

    return results


def _evaluate_predictor_target(
    data_slice_tuple: tuple[pl.LazyFrame, pl.Series],  # (X_lazy, y_series)
    task_config: AnalysisTask,
    meta_info: dict[str, Any],
    references: dict[str, pl.LazyFrame] | None = None,
    streaming: bool = False,
    **kwargs: Any,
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

    timeout_ctx = kwargs.get("timeout_ctx")
    cancellation_token = kwargs.get("cancellation_token")

    for m_name, params in metrics_with_params:
        # The third handler, given the same checkpoint as the other two. The
        # correlation scope yields one slice, so without this a task listing
        # several predictor/target metrics could not be interrupted at all -
        # the gap findings 458-461 closed everywhere else.
        if timeout_ctx is not None:
            timeout_ctx.check()
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()

        # Inject streaming param if enabled
        if streaming:
            params = params.copy()
            params["streaming"] = True

        metric_fn = get_metric_funcs([m_name])[0]
        metric_result, duration_ms = execute_metric(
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
    "each_row": _evaluate_slice_aggregate,
    "sampled": _evaluate_slice_aggregate,
    "partitioned": _evaluate_slice_aggregate,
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


def _resolve_evaluation_handler(
    scope_name: str,
) -> Callable[..., list[dict[str, Any]]] | None:
    """Resolve the evaluator for a built-in or third-party scope.

    Built-ins are explicit because a scope's slicing shape does not always
    communicate its evaluation semantics (``windowed`` is the notable case).
    A custom scope can use the public capability contract documented for scope
    plugins: predictor/target pairs use the correlation evaluator, scopes that
    iterate columns use the column evaluator, and aggregate or full-frame
    slices use the aggregate evaluator.
    """
    handler = EVALUATION_HANDLERS.get(scope_name)
    if handler is not None:
        return handler

    from quivra.capabilities import ScopeCapability
    from quivra.errors import ConfigError
    from quivra.scopes.strategies import get_scope

    try:
        capabilities = get_scope(scope_name).provides_capabilities
    except ConfigError:
        return None

    if ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR in capabilities:
        return _evaluate_predictor_target
    if ScopeCapability.ITERATES_OVER_COLUMNS in capabilities:
        return _evaluate_iterative_column_metrics
    if capabilities & {
        ScopeCapability.PROVIDES_AGGREGATE_SLICE,
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
    }:
        return _evaluate_slice_aggregate
    return None


def _process_slice_safe(
    data_slice: Any,
    meta_info: dict[str, Any],
    task_config: AnalysisTask,
    references_dict: dict[str, pl.LazyFrame] | None,
    streaming: bool = False,
    batch_metrics: bool = True,
    timeout_ctx: Any = None,
    cancellation_token: Any = None,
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
        elif isinstance(data_slice, tuple) and task_config.scope in (
            "correlation",
            "predictor_target_correlation",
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
    evaluation_func = _resolve_evaluation_handler(scope_name)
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
            data_slice,
            task_config,
            meta_info,
            references_dict,
            streaming=streaming,
            batch_metrics=batch_metrics,
            timeout_ctx=timeout_ctx,
            cancellation_token=cancellation_token,
        )
        results.extend(slice_results)
    except (TimeoutExpiredError, OperationCancelledError):
        # Not a slice failure. These say the *run* is over, and the broad
        # `except Exception` below would turn either into a
        # SLICE_EVALUATION_ERROR record - reporting exit 4 (METRIC_ERROR) for a
        # run that timed out, which is finding 439's defect arriving by a
        # different route. Measured before this line existed: a single-task
        # config under `--timeout 1` exited 4, not 8.
        raise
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
    streaming: bool = False,
    batch_metrics: bool = True,
) -> Iterator[dict[str, Any]]:
    """
    Yields results for a single AnalysisTask by iterating through data slices.

    Args:
        task_config: The analysis task configuration
        scope_iterator: Iterator yielding (data_slice, meta_info) tuples
        data_sources_cache: Optional dict of all loaded data sources for cross-table metrics
        cancellation_token: Optional token to check for cancellation requests
        on_progress: Optional callback for progress updates (current, total)
        timeout_ctx: Optional timeout context for time-limiting the operation
        executor: Optional executor for parallel slice processing
        streaming: If True, enable streaming mode for metrics
        batch_metrics: If True, batch compatible metrics into one query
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
                    streaming,
                    batch_metrics,
                )
            )

        # All work is submitted before waiting, so slices still execute in
        # parallel. Consume futures in submission order to keep the public
        # metric record order identical to sequential execution; completion
        # order varies with scheduling and made byte-for-byte results flaky.
        for future in futures:
            if cancellation_token:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx:
                timeout_ctx.check()

            processed_slices_count += 1
            if on_progress:
                on_progress(processed_slices_count, len(futures))

            try:
                results = _await_future(future, timeout_ctx, cancellation_token)
                yield from results
            except (TimeoutExpiredError, OperationCancelledError):
                # Ends the run rather than failing this slice; the handler below
                # would record it as a slice error and report exit 4.
                raise
            except Exception as e:
                # Ctrl-C reaches the *workers*, not just the parent. The signal
                # goes to the process group, so pool workers die first and the
                # parent is handed `BrokenProcessPool: A process in the process
                # pool was terminated abruptly` - an ordinary exception. Reported
                # as a slice failure, an interrupted parallel run exited 4 with a
                # message about the pool, when the parent already knew perfectly
                # well that cancellation had been requested.
                if cancellation_token is not None:
                    cancellation_token.raise_if_cancelled()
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
                data_slice,
                meta_info,
                task_config,
                references_dict,
                streaming=streaming,
                # Dropped here, so `--no-batch-metrics` did nothing at all
                # unless `--parallel` was also given: the executor branch above
                # passes it positionally, this one did not, and the default is
                # True.
                batch_metrics=batch_metrics,
                # Sequential path only. The parallel branch hands slices to an
                # executor, where a deadline object is neither picklable nor
                # meaningful in another process; that branch polls between
                # futures instead.
                timeout_ctx=timeout_ctx,
                cancellation_token=cancellation_token,
            )

    if processed_slices_count == 0:
        logger.warning(
            f"AnalysisTask '{task_config.name}': Scope strategy iterator yielded no data slices."
        )


#: Metric names the evaluator uses to report that a slice could not be
#: evaluated at all, rather than that a metric computed a bad value.
ERROR_METRIC_NAMES = frozenset({"EVALUATOR_SETUP_ERROR", "SLICE_EVALUATION_ERROR"})


#: How often to look at the clock while blocked on a worker.
_FUTURE_POLL_SECONDS = 0.25


def _await_future(
    future: Any, timeout_ctx: Any = None, cancellation_token: Any = None
) -> list[dict[str, Any]]:
    """Wait for a slice, checking the deadline and the token while blocked.

    `future.result()` with no argument blocks until the worker is done, so the
    checks around it only ran *between* slices. Under `--parallel` with
    `scope: each_column` there is one slice, hence one future, hence one check -
    taken before the wait began. Measured on a 3M-row file:

        --parallel, one task,  --timeout 1 -> exit 0 after 9.65s  (never fires)
        --parallel, six tasks, --timeout 1 -> exit 8 after 4.88s

    That is findings 458 and 459 on the branch I had excluded from both, on the
    strength of a comment I wrote saying it "polls between futures instead".
    True, and not sufficient: between futures is once when there is one future.

    The worker is not killed - a pool task cannot be interrupted from here - but
    the run stops and the executor is shut down by the caller.
    """
    while True:
        try:
            return list(future.result(timeout=_FUTURE_POLL_SECONDS))
        except FutureTimeout:
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            if timeout_ctx is not None:
                timeout_ctx.check()
        except Exception:
            # A worker that died because the whole process group was signalled
            # is a cancellation, not a slice failure. Checked before re-raising
            # so the real cause is reported.
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            raise


def is_error_record(record: dict[str, Any]) -> bool:
    """Whether a result row represents a metric or evaluator failure.

    The `error` field is checked first. It was not checked at all: the test was
    an "ERROR:" prefix on `value` plus a hand-kept set of metric names, and
    `_process_metric_result` writes that prefix only for a failed *metric*. A
    record built anywhere else - a task skipped because its data source could
    not be loaded - carries the message in both `value` and `error` with no
    prefix on either, so it read as a normal result.

    `api.py` already made this judgement correctly, testing `bool(error)` before
    falling back to the prefix. The two disagreed about the same record.
    """
    if record.get("error"):
        return True
    if str(record.get("value", "")).startswith("ERROR:"):
        return True
    return record.get("metric") in ERROR_METRIC_NAMES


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
    streaming: bool = False,
    batch_metrics: bool = True,
) -> tuple[list[dict[str, Any]], int, list[ThresholdViolation]]:
    """
    Runs a single AnalysisTask by iterating through data slices (from scope_iterator)
    and applying metrics using a dispatch mechanism based on the task's scope.

    Args:
        task_config: The analysis task configuration
        input_data_context: Primary LazyFrame (for logging/context)
        scope_iterator: Iterator yielding (data_slice, meta_info) tuples
        data_sources_cache: Optional dict of all loaded data sources
        cancellation_token: Optional token to check for cancellation requests
        on_progress: Optional callback for progress updates (current, total)
        timeout_ctx: Optional timeout context for time-limiting the operation
        executor: Optional executor for parallel slice processing
        streaming: If True, metrics will be requested to use streaming execution mode
        batch_metrics: If True, batch compatible metrics into one query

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
        streaming=streaming,
        batch_metrics=batch_metrics,
    ):
        if is_error_record(result):
            has_metric_errors = True
        all_task_results.append(result)

    if not all_task_results:
        # A task that evaluated no metric is not a successful validation. This
        # covers empty inputs, filters that select no columns, scopes that yield
        # no slices, and tasks with no configured checks. Returning success in
        # any of those cases makes an automation gate fail open.
        all_task_results.append(
            {
                "task_name": task_config.name,
                "scope": task_config.scope,
                "column": None,
                "metric": "EVALUATOR_SETUP_ERROR",
                "value": "Task produced no metric records",
                "error": "Task produced no metric records",
            }
        )
        has_metric_errors = True
        logger.error(
            "AnalysisTask '%s' produced no metric records; failing closed.",
            task_config.name,
        )

    logger.info(
        f"AnalysisTask '{task_config.name}' evaluation finished. Generated {len(all_task_results)} result records."
    )

    # Determine exit code based on results
    exit_code = ExitCode.METRIC_ERROR if has_metric_errors else ExitCode.SUCCESS

    violations = check_thresholds(
        all_task_results, task_config.thresholds, task_config.column_thresholds
    )
    # The `validators:` block was parsed and never evaluated - see
    # `validation.thresholds.apply_validators`.
    violations = apply_validators(
        all_task_results,
        task_config.validators,
        task_config.column_validators,
        violations,
    )
    if violations and not has_metric_errors:
        exit_code = ExitCode.THRESHOLD_VIOLATION
    if violations:
        for v in violations:
            logger.error(
                f"Threshold violation: {v.metric} on {v.column}: {v.value} {v.threshold_type} {v.threshold}"
            )

    return all_task_results, exit_code, violations
