import inspect
import logging
import time
from typing import Any, Callable, Dict, Optional, Tuple, Union

import polars as pl

from quivra.errors import MetricError
from quivra.metric_result import MetricResult

logger = logging.getLogger(__name__)


def execute_metric(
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

    sig = inspect.signature(metric_fn)
    accepts_references = "references" in sig.parameters

    # Build kwargs for metric call
    call_kwargs = parameters.copy()

    # Handle 'streaming' parameter safety
    # If the metric function does not accept 'streaming' or `**kwargs`, remove it.
    if "streaming" in call_kwargs:
        params_sig = sig.parameters
        accepts_streaming = "streaming" in params_sig
        accepts_kwargs = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params_sig.values()
        )

        if not accepts_streaming and not accepts_kwargs:
            # Metric does not support streaming, silently strip the argument
            # to prevent TypeError. The metric will run in default (non-streaming) mode.
            if logger.isEnabledFor(logging.DEBUG):
                logger.debug(
                    f"{log_context}: 'streaming' requested but metric does not accept it. Falling back to default execution."
                )
            call_kwargs.pop("streaming")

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
                else:
                    result = metric_fn(data_input)
                duration_ms = (time.perf_counter() - start_time) * 1000
                return MetricResult.from_legacy(result), duration_ms
            except Exception as retry_e:
                logger.error(
                    f"{log_context}: Failed retry: {retry_e}",
                    exc_info=True,
                )
                duration_ms = (time.perf_counter() - start_time) * 1000
                return MetricResult(
                    value=None, error=f"{type(retry_e).__name__}: {retry_e}"
                ), duration_ms

        logger.error(
            f"{log_context}: MetricError: {me}",
            exc_info=True,
        )
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(value=None, error=str(me)), duration_ms

    except Exception as e:
        logger.error(
            f"{log_context}: Unexpected error: {e}",
            exc_info=True,
        )
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(value=None, error=f"{type(e).__name__}: {e}"), duration_ms
