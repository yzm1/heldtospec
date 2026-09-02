import difflib
import inspect
import logging
import time
from typing import Any, Callable

import polars as pl

from heldtospec.errors import MetricError
from heldtospec.metric_result import MetricResult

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

    # Reject a parameter the metric cannot accept, before calling it.
    #
    # This used to be handled after the fact: a TypeError mentioning
    # "unexpected keyword argument" triggered a retry with *no parameters at
    # all*. Two things went wrong with that.
    #
    # One wrong name discarded the correct ones with it, so the reported error
    # named the wrong problem:
    #
    #   regex_match() got an unexpected keyword argument 'column'
    #   -> retry -> regex_match() missing 1 required positional argument: 'pattern'
    #
    # And when every parameter of a metric is optional the retry *succeeded*,
    # returning a confident wrong number:
    #
    #   correct parameter name   -> value=30.0 error=None
    #   MISTYPED parameter name  -> value=3.0  error=None
    #
    # The user asked for factor=10.0, got an answer computed with the default
    # factor=1.0, and nothing in the result said so - the threshold was then
    # evaluated against a number nobody chose. Fourteen shipped metrics take
    # only optional parameters, so this was reachable, not theoretical.
    accepts_var_kwargs = any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )
    if not accepts_var_kwargs:
        unknown = [key for key in call_kwargs if key not in sig.parameters]
        if unknown:
            accepted = [
                name
                for name, p in sig.parameters.items()
                if p.kind
                not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
                and name not in ("df", "df_slice", "self")
            ]
            details = []
            for key in unknown:
                close = difflib.get_close_matches(key, accepted, n=1, cutoff=0.6)
                details.append(
                    f"'{key}' (did you mean '{close[0]}'?)" if close else f"'{key}'"
                )
            message = (
                f"Metric '{metric_name}' does not accept "
                f"{', '.join(details)}. It accepts: "
                f"{', '.join(accepted) if accepted else 'no parameters'}."
            )
            logger.error("%s: %s", log_context, message)
            return MetricResult(value=None, error=message), 0.0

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
        # No retry-without-parameters here any more: see the pre-flight check
        # above. Silently recomputing with defaults turned a misconfiguration
        # into a wrong answer.
        # A TypeError here is a misconfigured metric call, which the message
        # already names. The stack is `inspect`/`functools` internals.
        logger.error(f"{log_context}: TypeError during metric execution: {e}")
        logger.debug("%s: TypeError traceback", log_context, exc_info=True)
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(value=None, error=f"TypeError: {e}"), duration_ms
    except MetricError as me:  # Raised by the registry's wrapper
        # The registry's wrapper has already logged this failure with the same
        # text; this line adds the task, column and metric it happened under.
        # Printing the stack a second time added eleven lines of installation
        # paths to a message that was already complete.
        logger.error(f"{log_context}: MetricError: {me}")
        logger.debug("%s: MetricError traceback", log_context, exc_info=True)
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(value=None, error=str(me)), duration_ms

    except Exception as e:
        # Deliberately keeps its traceback. The two handlers above catch
        # failures a config caused, where the stack is noise; this one is
        # reached when something went wrong that nobody predicted, and the
        # stack is the whole report.
        logger.error(
            f"{log_context}: Unexpected error: {e}",
            exc_info=True,
        )
        duration_ms = (time.perf_counter() - start_time) * 1000
        return MetricResult(value=None, error=f"{type(e).__name__}: {e}"), duration_ms
