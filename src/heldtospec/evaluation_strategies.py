# --- src/heldtospec/evaluation_strategies.py ---
"""Per-scope evaluation handlers, and the table that dispatches to them.

Extracted from `evaluator.py`, which had reached exactly the 900-line
maintainability ceiling -- the next line added to it would have failed the
gate, so any change to that file was blocked until something moved.

This block is the natural seam: the five handlers reference nothing defined
later in `evaluator.py`, and the dispatch table belongs beside the functions
it names rather than beside the code that consults it. `evaluator.py`
re-exports every name, so existing importers keep working.
"""

import logging
import time
from collections.abc import Callable
from typing import Any

import polars as pl

from heldtospec.execution.runner import execute_metric

from .capabilities import MetricInputMode
from .config import AnalysisTask, MetricSpec
from .config.utils import parse_metric_spec
from .evaluation_results import (
    ERROR_METRIC_NAMES as ERROR_METRIC_NAMES,
)
from .evaluation_results import (
    _metrics_for_col,
    _process_metric_result,
)
from .metric_result import MetricResult
from .registry import get_metric_metadata
from .registry import metrics as get_metric_funcs

logger = logging.getLogger(__name__)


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
