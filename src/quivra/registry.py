# --- src/quivra/registry.py ---

from collections.abc import Callable
from functools import wraps
from typing import Dict
from typing import List as TypingList

from .errors import ConfigError, MetricError

# Import the configured logger instance directly
from .log import logger

# Global registry dictionary {metric_name: callable_metric_object}
_REGISTRY: dict[str, Callable] = {}


def _catch_and_log_metric(
    metric_callable: Callable, metric_name_for_log: str
) -> Callable:
    """Internal wrapper to catch errors during metric execution and raise MetricError."""

    @wraps(metric_callable)  # Preserve metadata of the original callable
    def _inner(*args, **kwargs):
        """Wrapped metric execution."""
        try:
            # Use the imported logger instance
            logger.debug(f"Executing metric '{metric_name_for_log}'")
            result = metric_callable(*args, **kwargs)
            logger.debug(f"Metric '{metric_name_for_log}' Succeeded.")
            return result
        except Exception as exc:
            # Log the full error details here using the imported logger
            logger.error(f"Metric '{metric_name_for_log}' FAILED: {exc}", exc_info=True)
            # Raise a specific MetricError, chaining the original exception
            raise MetricError(f"Metric '{metric_name_for_log}' failed: {exc}") from exc

    return _inner


def register(cls_or_fn):
    """
    Decorator to register a metric class or function.
    - If decorating a class, it must have a `name` attribute and be callable (implement `__call__`).
    - If decorating a function, it should ideally have a `.name` attribute assigned *after* definition,
          otherwise its `__name__` will be used.
    - The registered object in the registry will be the wrapped callable (instance or function).
    """
    metric_obj_instance_or_func = cls_or_fn
    is_class = isinstance(cls_or_fn, type)

    if is_class:
        # Instantiate the class
        try:
            metric_obj_instance_or_func = cls_or_fn()
        except Exception as e:
            # Raise ConfigError if instantiation fails (likely config issue)
            raise ConfigError(
                f"Failed to instantiate metric class {cls_or_fn.__name__}: {e}"
            ) from e

    # Determine the metric name: explicit 'name' attribute > function/class '__name__'
    metric_name = getattr(metric_obj_instance_or_func, "name", None)
    if (
        not metric_name and not is_class and hasattr(cls_or_fn, "name")
    ):  # Check original func if name assigned later
        metric_name = cls_or_fn.name
    if not metric_name:  # Fallback to class/function name
        metric_name = getattr(cls_or_fn, "__name__", str(cls_or_fn))

    # Validate the final object is callable
    if not callable(metric_obj_instance_or_func):
        raise ConfigError(
            f"Metric object for '{metric_name}' must be callable (e.g., implement __call__)."
        )

    if metric_name in _REGISTRY:
        logger.warning(
            f"Re-registering metric '{metric_name}' (overwriting previous definition)."
        )

    # Store the *wrapped* callable object in the registry
    _REGISTRY[metric_name] = _catch_and_log_metric(
        metric_obj_instance_or_func, metric_name
    )
    logger.debug(f"Registered metric: '{metric_name}'")

    # Return the original class/function to allow standard Python usage if needed
    return cls_or_fn


def metric(name: str) -> Callable:
    """Retrieve a registered metric callable by name."""
    try:
        return _REGISTRY[name]
    except KeyError:
        available = list(_REGISTRY.keys())
        # Raise ConfigError as this usually indicates a typo in the config YAML
        raise ConfigError(
            f"Metric '{name}' not found. Available metrics: {available or 'None registered.'}"
        ) from None


def metrics(names: list[str]) -> list[Callable]:
    """Retrieve a list of registered metric callables by their names."""
    return [metric(n) for n in names]


def get_all_metrics() -> dict[str, Callable]:
    """Return a copy of the metric registry {name: callable}."""
    return _REGISTRY.copy()
