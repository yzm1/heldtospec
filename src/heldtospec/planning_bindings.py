"""Whether a metric can bind to the scope and columns it was given.

Split out of `planning.py`, which the maintainability gate caps at 900 lines
and which reached 908 when the project was renamed: the final package name is
longer than its predecessor, and the formatter rewrapped enough call sites to
cross the limit. Trimming eight lines back would have left the module
sitting on the cap, so this takes the seam that was already there.

These six are the preflight compatibility checks -- the ones that reject a
metric named with the wrong input mode, or bound to columns the source does
not have, before any data is read. They call nothing else in `planning`, only
the configuration and capability types, which is what made them separable.
"""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Mapping
from typing import Any

from .capabilities import MetricInputMode, ScopeCapability
from .config import AnalysisTask
from .config.utils import parse_metric_spec
from .errors import ConfigError


def _validate_metric_input_mode(
    task: AnalysisTask,
    metric_name: str,
    parameters: Mapping[str, Any],
    input_mode: MetricInputMode,
    scope_capabilities: set[ScopeCapability],
) -> None:
    """Reject a metric/scope pairing whose invocation shape is ambiguous."""
    if input_mode is MetricInputMode.COLUMN:
        if ScopeCapability.ITERATES_OVER_COLUMNS not in scope_capabilities:
            raise ConfigError(
                f"Task '{task.name}' metric '{metric_name}' requires column input, "
                f"but aggregate scope '{task.scope}' does not iterate columns"
            )
        return

    if input_mode is MetricInputMode.PREDICTOR_TARGET:
        if ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR not in scope_capabilities:
            raise ConfigError(
                f"Task '{task.name}' metric '{metric_name}' requires "
                f"predictor/target input, which scope '{task.scope}' does not provide"
            )
        return

    if ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR in scope_capabilities:
        raise ConfigError(
            f"Task '{task.name}' metric '{metric_name}' requires slice input, but "
            f"scope '{task.scope}' yields predictor/target pairs"
        )

    if any(
        _metric_spec_matches(spec, metric_name, parameters)
        for rule in task.column_metrics
        for spec in rule.metrics
    ):
        raise ConfigError(
            f"Task '{task.name}' metric '{metric_name}' requires slice input and "
            "cannot be used in a column-specific rule"
        )


def _validate_metric_binding(
    task: AnalysisTask,
    metric_callable: Callable[..., Any],
    parameters: Mapping[str, Any],
    *,
    streaming: bool,
    predictor_target: bool,
) -> None:
    signature = inspect.signature(metric_callable)
    kwargs = dict(parameters)
    accepts_kwargs = any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )
    if task.references and ("references" in signature.parameters or accepts_kwargs):
        kwargs["references"] = {}
    if streaming and ("streaming" in signature.parameters or accepts_kwargs):
        kwargs["streaming"] = True
    positional = (object(), object()) if predictor_target else (object(),)
    try:
        signature.bind(*positional, **kwargs)
    except TypeError as error:
        raise ConfigError(
            f"Task '{task.name}' cannot call metric "
            f"'{getattr(metric_callable, '__name__', type(metric_callable).__name__)}': "
            f"{error}"
        ) from error


def _validate_column_bindings(task: AnalysisTask, columns: list[str]) -> None:
    for rule in task.column_metrics:
        for pattern in rule.cols:
            try:
                compiled = re.compile(pattern)
            except re.error as error:
                raise ConfigError(
                    f"Task '{task.name}' has invalid column pattern '{pattern}': {error}"
                ) from error
            if not any(
                column == pattern or compiled.fullmatch(column) for column in columns
            ):
                raise ConfigError(
                    f"Task '{task.name}' column pattern '{pattern}' matches no "
                    f"resolved column. Available: {columns}"
                )


def _columns_for_metric(
    task: AnalysisTask,
    metric_name: str,
    parameters: Mapping[str, Any],
    columns: list[str],
) -> tuple[str, ...]:
    if not columns:
        return ()
    matched: list[str] = []
    for column in columns:
        selected = task.default_metrics
        for rule in task.column_metrics:
            if any(
                column == pattern or re.fullmatch(pattern, column)
                for pattern in rule.cols
            ):
                selected = rule.metrics
                break
        if any(
            _metric_spec_matches(spec, metric_name, parameters) for spec in selected
        ):
            matched.append(column)
    return tuple(matched)


def _metric_spec_matches(
    spec: Any, metric_name: str, parameters: Mapping[str, Any]
) -> bool:
    spec_name, spec_parameters = parse_metric_spec(spec)
    return spec_name == metric_name and spec_parameters == parameters


def _structural_columns(options: Any) -> set[str]:
    columns: set[str] = set()
    for attribute in (
        "group_by",
        "order_by",
        "partition_by",
        "timestamp_col",
        "target_column",
    ):
        value = getattr(options, attribute, None)
        if isinstance(value, str):
            columns.add(value)
        elif isinstance(value, list):
            columns.update(str(item) for item in value)
    predictors = getattr(options, "predictor_columns", None)
    if isinstance(predictors, list):
        columns.update(str(item) for item in predictors)
    return columns
