# --- src/heldtospec/evaluator.py ---

import logging
from collections.abc import Callable, Iterator
from concurrent.futures import Executor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

import polars as pl

from heldtospec.validation.thresholds import (
    ThresholdViolation,
    apply_validators,
    check_thresholds,
)

from .cancellation import CancellationToken
from .config import AnalysisTask
from .errors import (
    ExitCode,
    OperationCancelledError,
    TimeoutExpiredError,
)
from .evaluation_results import (
    ERROR_METRIC_NAMES as ERROR_METRIC_NAMES,
)
from .evaluation_results import (
    _serialize_metric_value,
    is_error_record,
)
from .ingest.core import warn_if_empty_slice_is_actually_unreadable
from .progress import ProgressCallback
from .timeout import NullTimeoutContext, TimeoutContext

logger = logging.getLogger(__name__)


# --- Evaluation Logic for different Data View Strategies ---
#
# Moved to `evaluation_strategies.py` when this file hit the 900-line ceiling.
# Re-exported rather than relocated outright: one module and seven test files
# import these names from here. The `X as X` form is deliberate -- plain
# `from .m import X` reads as an unused import and gets pruned, which passes
# lint and breaks every one of those importers.
# `_metrics_for_col` and `_process_metric_result` were imported here for the
# handlers' use and, through that, reachable as `heldtospec.evaluator.<name>` --
# which is how seven test modules import them. Moving the handlers made the
# imports unused here and ruff pruned them, so the re-export is explicit now
# rather than a side effect of where the code happened to live.
from .evaluation_results import _metrics_for_col as _metrics_for_col
from .evaluation_results import _process_metric_result as _process_metric_result
from .evaluation_strategies import EVALUATION_HANDLERS as EVALUATION_HANDLERS
from .evaluation_strategies import (
    _evaluate_batched_metrics as _evaluate_batched_metrics,
)
from .evaluation_strategies import (
    _evaluate_iterative_column_metrics as _evaluate_iterative_column_metrics,
)
from .evaluation_strategies import (
    _evaluate_metric_specs_on_slice as _evaluate_metric_specs_on_slice,
)
from .evaluation_strategies import (
    _evaluate_predictor_target as _evaluate_predictor_target,
)
from .evaluation_strategies import (
    _evaluate_slice_aggregate as _evaluate_slice_aggregate,
)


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

    from heldtospec.capabilities import ScopeCapability
    from heldtospec.errors import ConfigError
    from heldtospec.scopes.strategies import get_scope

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

    if is_slice_empty and isinstance(data_slice, pl.LazyFrame):
        warn_if_empty_slice_is_actually_unreadable(data_slice, task_config.name)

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
        except (Exception, KeyboardInterrupt):
            # A worker that died because the whole process group was signalled
            # is a cancellation, not a slice failure. Checked before re-raising
            # so the real cause is reported.
            #
            # KeyboardInterrupt too: a worker interrupted *inside* a metric,
            # rather than between tasks, catches it and sends it back through
            # the future. Uncaught here it reached `__main__` and the run
            # exited 130, "interrupted before anything ran", instead of 9.
            # Which of the two a Ctrl-C produced depended on where the worker
            # was when the signal landed. The parent's own SIGINT never gets
            # here: the CLI's handler turns it into the token, and a forced
            # second quit is SystemExit.
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            raise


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
            # `on {v.column}` unconditionally printed `on None` for every
            # table-scoped metric, which reads as a bug in a CI log --
            # `Threshold violation: row_count on None: 2.0 min 1000.0`. A
            # table-scoped metric has no column, so the clause is dropped
            # rather than filled with a placeholder. The three other places
            # that render a violation already guard this (`results.py`
            # substitutes "table", `cli/errors.py` twice); the log line, the
            # one an operator is most likely to read, was the one that did not.
            location = f" on {v.column}" if v.column else ""
            logger.error(
                f"Threshold violation: {v.metric}{location}: "
                f"{v.value} {v.threshold_type} {v.threshold}"
            )

    return all_task_results, exit_code, violations
