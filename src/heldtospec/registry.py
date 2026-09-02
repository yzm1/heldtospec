# --- src/heldtospec/registry.py ---

import math
from dataclasses import dataclass
from enum import Enum
from functools import wraps
from types import ModuleType
from typing import Any, Callable, TypeVar, cast, overload

from .capabilities import MetricInputMode, ScopeCapability
from .errors import (
    ConfigError,
    MetricError,
    OperationCancelledError,
    TimeoutExpiredError,
)

# Import the configured logger instance directly
from .log import logger


class MetricCategory(str, Enum):
    """Standard metric categories for organizing and filtering metrics.

    These categories help users understand the purpose of each metric and enable
    filtering/grouping in the CLI and documentation.

    Categories:
        BASIC_STATS: Basic statistical measures (mean, median, std, min, max, percentiles)
        COMPLETENESS: Data completeness and presence checks (null %, row counts, data exists)
        VALIDITY: Data validity and format checks (range, enum, regex, type checks)
        CONSISTENCY: Cross-record consistency checks (stability, anomaly detection)
        UNIQUENESS: Uniqueness and cardinality metrics
        CORRELATION: Correlation and relationship metrics (Pearson r, predictor-target analysis)
        QUALITY: LLM/ML quality assessment metrics (reasoning quality, hallucination detection)
        NETWORK: Network/URL validation metrics (source validation)
        OTHER: Miscellaneous or uncategorized metrics
    """

    BASIC_STATS = "basic_stats"
    COMPLETENESS = "completeness"
    VALIDITY = "validity"
    CONSISTENCY = "consistency"
    UNIQUENESS = "uniqueness"
    CORRELATION = "correlation"
    QUALITY = "quality"
    NETWORK = "network"
    OTHER = "other"


_BUILTIN_CATEGORY_BY_MODULE: tuple[tuple[str, MetricCategory], ...] = (
    ("heldtospec.metrics.cross_table.keys", MetricCategory.UNIQUENESS),
    ("heldtospec.metrics.cross_table", MetricCategory.CONSISTENCY),
    ("heldtospec.metrics.validity", MetricCategory.VALIDITY),
    ("heldtospec.metrics.network", MetricCategory.NETWORK),
    ("heldtospec.metrics.basic_stats", MetricCategory.BASIC_STATS),
    ("heldtospec.metrics.stats", MetricCategory.BASIC_STATS),
    ("heldtospec.metrics.completeness", MetricCategory.COMPLETENESS),
    ("heldtospec.metrics.table_checks", MetricCategory.COMPLETENESS),
    ("heldtospec.metrics.correlation", MetricCategory.CORRELATION),
    ("heldtospec.metrics.consistency_checks", MetricCategory.CONSISTENCY),
    ("heldtospec.metrics.stability_checks", MetricCategory.CONSISTENCY),
    ("heldtospec.metrics.temporal", MetricCategory.CONSISTENCY),
    ("heldtospec.metrics.schema_checks", MetricCategory.VALIDITY),
    ("heldtospec.metrics.string_checks", MetricCategory.VALIDITY),
)

_BUILTIN_CATEGORY_BY_NAME: dict[str, MetricCategory] = {
    "row_count": MetricCategory.COMPLETENESS,
    "row_count_range": MetricCategory.COMPLETENESS,
    "column_null_percentage": MetricCategory.COMPLETENESS,
    "column_existence": MetricCategory.COMPLETENESS,
    "data_exists_in_slice": MetricCategory.COMPLETENESS,
    "column_cardinality": MetricCategory.UNIQUENESS,
    "column_uniqueness_percentage": MetricCategory.UNIQUENESS,
    "duplicate_row_count": MetricCategory.UNIQUENESS,
    "composite_key_unique": MetricCategory.UNIQUENESS,
    "join_key_uniqueness": MetricCategory.UNIQUENESS,
    "primary_key_valid": MetricCategory.UNIQUENESS,
    "unique_key_check": MetricCategory.UNIQUENESS,
    "column_order_check": MetricCategory.VALIDITY,
    "freshness_check": MetricCategory.CONSISTENCY,
    "partition_balance": MetricCategory.CONSISTENCY,
}


def _resolve_category(
    target: Any, metric_name: str, category: str | MetricCategory
) -> str | MetricCategory:
    """Classify core metrics while leaving plugin defaults explicitly open.

    Third-party metrics that omit ``category=`` remain ``other``. Core metrics
    have a stable module taxonomy, so showing 80 nearly useless ``other`` rows
    in ``plugins list`` discards information HeldToSpec already owns.
    """
    if category != MetricCategory.OTHER:
        return category

    if inferred := _BUILTIN_CATEGORY_BY_NAME.get(metric_name):
        return inferred

    module = getattr(target, "__module__", "")
    for prefix, inferred in _BUILTIN_CATEGORY_BY_MODULE:
        if module == prefix or module.startswith(prefix + "."):
            return inferred
    return category


@dataclass
class MetricMetadata:
    """Metadata for a registered metric.

    Attributes:
        callable: The wrapped metric function/callable
        name: The metric's registered name
        description: Optional human-readable description
        category: Metric category (use MetricCategory enum values or string)
        capabilities: Set of ScopeCapability requirements for this metric
        input_mode: Shape consumed by one invocation of the metric
        returns: Type description of the metric's return value (for documentation)
        parameters: Optional parameter schema for parameterized metrics.
                   Schema format: {"param_name": {"type": <type>, "required": bool, ...}}
    """

    callable: Callable[..., Any]
    name: str
    description: str | None = None
    category: str | MetricCategory = MetricCategory.OTHER
    capabilities: set[ScopeCapability] | None = None
    input_mode: MetricInputMode = MetricInputMode.COLUMN
    returns: str = "MetricResult"
    parameters: dict[str, dict[str, Any]] | None = None
    can_batch: bool = False

    def __post_init__(self) -> None:
        """Normalize category to string value."""
        if isinstance(self.category, MetricCategory):
            object.__setattr__(self, "category", self.category.value)


# Global registry dictionary {metric_name: MetricMetadata}
_REGISTRY: dict[str, MetricMetadata] = {}

# The decorator leaves the complete registration beside the original object.
# Discovery can therefore rebuild a deliberately cleared registry without
# re-executing module code and replacing every function/class object.
_REGISTRATION_ATTR = "__heldtospec_metric_metadata__"

_RegisterTarget = TypeVar("_RegisterTarget")


def clear_registry() -> None:
    """Clears the metric registry. Useful for testing."""
    _REGISTRY.clear()


def _restore_module_registrations(module: ModuleType) -> int:
    """Restore registrations owned by an already-imported metric module.

    Reloading a module merely to re-run ``@register`` changes the identity of
    every function and class it defines. Compatibility modules that re-export
    those objects then retain stale references, and a registry clear followed
    by discovery becomes order-dependent. The decorator records its finished
    metadata on the original target, so recovery can preserve both module
    state and public object identity.

    Imported re-exports are deliberately ignored: their ``__module__`` points
    at the defining module, which will restore them when discovery reaches it.
    The return value lets the loader retain reload as a compatibility fallback
    for third-party modules imported before this metadata protocol existed.
    """
    restored = 0
    seen: set[int] = set()
    for candidate in vars(module).values():
        candidate_id = id(candidate)
        if candidate_id in seen:
            continue
        seen.add(candidate_id)
        if getattr(candidate, "__module__", None) != module.__name__:
            continue
        metadata = getattr(candidate, _REGISTRATION_ATTR, None)
        if not isinstance(metadata, MetricMetadata):
            continue
        _REGISTRY[metadata.name] = metadata
        restored += 1
    return restored


def _validate_parameters(schema: dict[str, dict[str, Any]], metric_name: str) -> None:
    """Validate parameters schema structure and contents.

    Args:
        schema: Parameter schema dictionary to validate
        metric_name: Name of the metric (for error messages)

    Raises:
        ConfigError: If schema structure is invalid

    Schema format:
        {
            "param_name": {
                "type": <Python type>,          # Required: str, int, float, bool, list, dict
                "required": bool,                # Optional: default False
                "default": <value>,              # Required if not required
                "description": str               # Optional: parameter description
            }
        }
    """
    if not isinstance(schema, dict):
        raise ConfigError(f"Metric '{metric_name}': parameters must be a dict")

    valid_types = (str, int, float, bool, list, dict)

    for param_name, param_def in schema.items():
        if not isinstance(param_def, dict):
            raise ConfigError(
                f"Metric '{metric_name}': parameters['{param_name}'] must be a dict"
            )

        # Check required 'type' field
        if "type" not in param_def:
            raise ConfigError(
                f"Metric '{metric_name}': parameters['{param_name}'] missing 'type' field"
            )

        # Validate type is a valid Python type
        param_type = param_def["type"]
        if param_type not in valid_types:
            # !r matters here. The natural mistake is writing "float" instead of
            # float, and plain interpolation rendered that as
            #   has invalid type float. Must be one of: str, int, float, ...
            # - the rejected value printed identically to an accepted one, so
            # the message argued with itself. The quotes are the whole tell.
            raise ConfigError(
                f"Metric '{metric_name}': param '{param_name}' has invalid type "
                f"{param_type!r}. Must be one of the Python types: "
                f"{', '.join(t.__name__ for t in valid_types)} "
                f"(the type itself, not its name as a string)"
            )

        # Check 'required' field if present
        if "required" in param_def and not isinstance(param_def["required"], bool):
            raise ConfigError(
                f"Metric '{metric_name}': param '{param_name}' 'required' field must be bool"
            )

        # Check default exists if parameter is optional
        is_required = param_def.get("required", False)
        if not is_required and "default" not in param_def:
            raise ConfigError(
                f"Metric '{metric_name}': param '{param_name}' is optional but has no 'default' value"
            )


#: Exceptions that mean "stop", not "this metric produced an error". They must
#: propagate unchanged rather than being wrapped as MetricError.
_CONTROL_FLOW_ERRORS = (OperationCancelledError, TimeoutExpiredError)


def _reject_silent_nan(result: Any, metric_name: str) -> Any:
    """A metric may not answer NaN and call it a success.

    NaN is the one float no threshold can act on: `nan < rule.min` and
    `nan > rule.max` are both False, so a NaN satisfies every bound and the run
    exits 0. It is also indistinguishable from a real measurement to anything
    reading the results frame.

    `validation/thresholds.py` refuses to compare NaN and warns that the rule
    did not run (finding 399); this is the same contract enforced at the source,
    so the value never enters the results frame in the first place.

    Applied centrally rather than per metric because the defect kept recurring in
    places no static sweep reached: `column_skewness` and `column_kurtosis` on a
    constant column (finding 434), and `column_stddev`, `column_mean`,
    `column_sum` and `column_median` on a column mixing `+inf` and `-inf`.
    Individual guards give better messages and are kept where they exist; this
    catches the ones nobody has thought of yet, including in third-party metrics.

    Infinity is deliberately left alone. `inf > 0.1` is True, so an infinite
    result orders correctly and is a real answer rather than an absent one.

    That reasoning holds where the infinity is the true answer -- a column
    containing `+inf`. It does not hold for one produced by overflow, and
    those exist: `column_stddev` on `[1e-300, 1e300]` answers `inf` where the
    true value is 7.07e299, comfortably inside float range. The intermediate
    square overflows, not the result.

    Left as it is on purpose. Polars and numpy both answer `inf` here
    (`statistics.stdev` does not, using a more careful algorithm), so the
    behaviour is the ecosystem's rather than this metric's, and avoiding it
    would mean not using `Series.std()`. Recorded because the rule above
    reads as though every infinity is a real measurement, and this one is
    not.
    """
    value = getattr(result, "value", None)
    if (
        isinstance(value, float)
        and math.isnan(value)
        and getattr(result, "error", None) is None
    ):
        logger.warning(
            "Metric '%s' returned NaN, which no threshold can evaluate; "
            "reporting it as an error rather than as a value.",
            metric_name,
        )
        result.value = None
        result.error = (
            f"{metric_name} produced an undefined result (NaN) - typically a "
            "column with no variance, or one mixing +inf and -inf."
        )
    return result


def _catch_and_log_metric(
    metric_callable: Callable[..., Any], metric_name_for_log: str
) -> Callable[..., Any]:
    """Internal wrapper to catch errors during metric execution and raise MetricError."""

    @wraps(metric_callable)  # Preserve metadata of the original callable
    def _inner(*args: Any, **kwargs: Any) -> Any:
        """Wrapped metric execution."""
        try:
            # Use the imported logger instance
            logger.debug("Executing metric '%s'", metric_name_for_log)
            result = metric_callable(*args, **kwargs)
            logger.debug("Metric '%s' Succeeded.", metric_name_for_log)
            return _reject_silent_nan(result, metric_name_for_log)
        except _CONTROL_FLOW_ERRORS:
            # Cancellation and timeout are control flow, not metric failures.
            # Both subclass Exception, so the blanket handler below converted
            # them into MetricError - which the pipeline then treats as "this
            # metric failed" and, depending on the degradation policy, keeps
            # going. A request to stop must not be downgraded into a result.
            #
            # Not currently reachable from the built-in machinery: the timeout
            # is cooperative and polled between metrics rather than raised
            # inside them. It is reachable for a custom metric that cooperates
            # with cancellation, and would become live if timeouts ever moved
            # to signal-based interruption.
            raise
        except Exception as exc:
            # The message carries everything a user can act on - the metric and
            # the exception text, which for a bad `regex_match` pattern reads
            # "Invalid regex pattern '[unclosed': unterminated character set at
            # position 0". The traceback under it was twenty lines of
            # `re/_parser.py` internals and installation paths, printed by
            # default, for a mistake in a config file. Every other failure this
            # CLI reports is a clean message.
            #
            # It moves to DEBUG rather than going away: `--log-level DEBUG`
            # still produces the full chain, and the `MetricError` raised below
            # keeps the same text either way.
            logger.error("Metric '%s' FAILED: %s", metric_name_for_log, exc)
            logger.debug("Metric '%s' traceback", metric_name_for_log, exc_info=True)
            # Raise a specific MetricError, chaining the original exception
            raise MetricError(f"Metric '{metric_name_for_log}' failed: {exc}") from exc

    return _inner


def _reject_a_positional_name(cls_or_fn: Any) -> None:
    """Diagnose `@register("my_metric")`, which is not how naming works here.

    `register` takes no metric name: it comes from the function or class name,
    or from a `name` attribute. But `@register("name")` is the idiom Flask,
    click and pytest use, so it is the first thing many readers will try.

    Without this, the string was taken as the metric object and the failure
    surfaced as `Metric object for 'my_metric' must be callable`, which names
    the string as though it were the user's function and sends them to inspect
    code that is fine. The mistake is one line up, in the decorator call.
    """
    if not isinstance(cls_or_fn, str):
        return
    raise ConfigError(
        f"register() does not take a metric name, so {cls_or_fn!r} was read as "
        "the metric itself. The name comes from the function or class name, or "
        f"from a `name` attribute. Write `@register` above a function called "
        f"`{cls_or_fn}`, or `@register` above a class with `name = "
        f'"{cls_or_fn}"`. Keyword arguments such as `@register(description=...)` '
        "are supported."
    )


@overload
def register(
    cls_or_fn: _RegisterTarget,
    *,
    description: str | None = None,
    category: str | MetricCategory = MetricCategory.OTHER,
    capabilities: set[ScopeCapability] | None = None,
    input_mode: MetricInputMode | str | None = None,
    returns: str = "MetricResult",
    parameters: dict[str, dict[str, Any]] | None = None,
) -> _RegisterTarget: ...


@overload
def register(
    cls_or_fn: None = None,
    *,
    description: str | None = None,
    category: str | MetricCategory = MetricCategory.OTHER,
    capabilities: set[ScopeCapability] | None = None,
    input_mode: MetricInputMode | str | None = None,
    returns: str = "MetricResult",
    parameters: dict[str, dict[str, Any]] | None = None,
) -> Callable[[_RegisterTarget], _RegisterTarget]: ...


def register(
    cls_or_fn: Any | None = None,
    *,
    description: str | None = None,
    category: str | MetricCategory = MetricCategory.OTHER,
    capabilities: set[ScopeCapability] | None = None,
    input_mode: MetricInputMode | str | None = None,
    returns: str = "MetricResult",
    parameters: dict[str, dict[str, Any]] | None = None,
) -> Any:
    """Register a metric and its discovery, validation, and batching metadata."""
    _reject_a_positional_name(cls_or_fn)

    def _decorator(target: Any) -> Any:
        """Internal decorator function that performs the registration."""
        metric_obj_instance_or_func = target
        is_class = isinstance(target, type)

        if is_class:
            # Instantiate the class
            try:
                metric_obj_instance_or_func = target()
            except Exception as e:
                # Raise ConfigError if instantiation fails (likely config issue)
                raise ConfigError(
                    f"Failed to instantiate metric class {target.__name__}: {e}"
                ) from e

        # Determine the metric name: explicit 'name' attribute > function/class '__name__'
        metric_name = getattr(metric_obj_instance_or_func, "name", None)
        if (
            not metric_name and not is_class and hasattr(target, "name")
        ):  # Check original func if name assigned later
            metric_name = target.name
        if not metric_name:  # Fallback to class/function name
            metric_name = getattr(target, "__name__", str(target))

        # Ensure metric_name is a string
        metric_name = str(metric_name)

        # Validate the final object is callable
        if not callable(metric_obj_instance_or_func):
            raise ConfigError(
                f"Metric object for '{metric_name}' must be callable (e.g., implement __call__)."
            )

        # Validate parameters if provided
        if parameters is not None:
            _validate_parameters(parameters, metric_name)

        # Auto-detect batchability
        can_batch = hasattr(metric_obj_instance_or_func, "expression") and callable(
            metric_obj_instance_or_func.expression
        )

        # Determine description: explicit parameter > docstring > placeholder
        metric_description = description
        if metric_description is None:
            # Fallback to docstring first line
            doc = getattr(metric_obj_instance_or_func, "__doc__", None)
            if doc and doc.strip():
                # Extract first line of docstring
                metric_description = doc.strip().split("\n")[0]
            else:
                metric_description = "No description available"

        # Get capabilities from the class/function if not explicitly provided
        final_capabilities = capabilities
        if final_capabilities is None:
            final_capabilities = getattr(
                metric_obj_instance_or_func, "requires_capabilities", set()
            )
        # Ensure capabilities is a set
        if not isinstance(final_capabilities, set):
            final_capabilities = (
                set(final_capabilities) if final_capabilities else set()
            )

        configured_input_mode = input_mode
        if configured_input_mode is None:
            configured_input_mode = getattr(
                metric_obj_instance_or_func,
                "input_mode",
                None,
            )
        if configured_input_mode is None:
            if ScopeCapability.PROVIDES_PREDICTOR_TARGET_PAIR in final_capabilities:
                configured_input_mode = MetricInputMode.PREDICTOR_TARGET
            elif final_capabilities & {
                ScopeCapability.PROVIDES_AGGREGATE_SLICE,
                ScopeCapability.PROVIDES_FULL_DATASOURCE,
            }:
                configured_input_mode = MetricInputMode.SLICE
            else:
                configured_input_mode = MetricInputMode.COLUMN
        try:
            final_input_mode = MetricInputMode(configured_input_mode)
        except ValueError as error:
            choices = ", ".join(mode.value for mode in MetricInputMode)
            raise ConfigError(
                f"Metric '{metric_name}': input_mode must be one of {choices}; "
                f"got {configured_input_mode!r}"
            ) from error

        final_category = _resolve_category(target, metric_name, category)

        if metric_name in _REGISTRY:
            existing_metadata = _REGISTRY[metric_name]
            # Check if metadata matches (ignoring the callable itself which changes on reload)
            # This prevents warning spam during tests/reloads while still catching actual conflicts
            if (
                existing_metadata.description == metric_description
                and existing_metadata.category == final_category
                and existing_metadata.capabilities == final_capabilities
                and existing_metadata.input_mode == final_input_mode
                and existing_metadata.returns == returns
                and existing_metadata.parameters == parameters
            ):
                logger.debug(
                    "Re-registering identical metric '%s' (likely module reload).",
                    metric_name,
                )
            else:
                logger.warning(
                    "Re-registering metric '%s' with DIFFERENT metadata (overwriting previous definition).",
                    metric_name,
                )

        # Store MetricMetadata with the *wrapped* callable in the registry
        wrapped_callable = _catch_and_log_metric(
            metric_obj_instance_or_func, metric_name
        )

        # If batchable, ensure the wrapper exposes the expression method
        if can_batch:
            cast(
                Any, wrapped_callable
            ).expression = metric_obj_instance_or_func.expression

        metric_metadata = MetricMetadata(
            callable=wrapped_callable,
            name=metric_name,
            description=metric_description,
            category=final_category,
            capabilities=final_capabilities,
            input_mode=final_input_mode,
            returns=returns,
            parameters=parameters,
            can_batch=can_batch,
        )
        _REGISTRY[metric_name] = metric_metadata
        try:
            setattr(target, _REGISTRATION_ATTR, metric_metadata)
        except (AttributeError, TypeError):
            # Most supported targets are normal functions/classes and accept
            # attributes. A callable extension object with slots may not; the
            # loader will use its existing reload fallback in that rare case.
            logger.debug(
                "Metric target '%s' cannot retain registration metadata",
                metric_name,
            )
        logger.debug(
            "Registered metric: '%s' [category=%s] with description: '%s'",
            metric_name,
            final_category,
            metric_description,
        )

        # Return the original class/function to allow standard Python usage if needed
        return target

    # Support both @register and @register(...) syntax
    if cls_or_fn is None:
        # Called with parentheses: @register(description="...")
        return _decorator
    else:
        # Called without parentheses: @register
        return cast(Callable[..., Any], _decorator(cls_or_fn))


def metric(name: str) -> Callable[..., Any]:
    """Retrieve a registered metric callable by name.

    Args:
        name: The metric name to retrieve

    Returns:
        The wrapped callable for the metric

    Raises:
        ConfigError: If metric not found in registry
    """
    try:
        return _REGISTRY[name].callable
    except KeyError:
        available = list(_REGISTRY.keys())
        # Raise ConfigError as this usually indicates a typo in the config YAML
        raise ConfigError(
            f"Metric '{name}' not found. Available metrics: {available or 'None registered.'}"
        ) from None


def metrics(names: list[str]) -> list[Callable[..., Any]]:
    """Retrieve a list of registered metric callables by their names.

    Args:
        names: List of metric names to retrieve

    Returns:
        List of wrapped callables
    """
    return [metric(n) for n in names]


def get_metric_metadata(name: str) -> MetricMetadata:
    """Retrieve the full metadata for a registered metric.

    Args:
        name: The metric name to retrieve

    Returns:
        MetricMetadata object containing callable, name, and description

    Raises:
        ConfigError: If metric not found in registry
    """
    try:
        return _REGISTRY[name]
    except KeyError:
        available = list(_REGISTRY.keys())
        raise ConfigError(
            f"Metric '{name}' not found. Available metrics: {available or 'None registered.'}"
        ) from None


def get_all_metrics() -> dict[str, Callable[..., Any]]:
    """Return a dictionary of all metric callables {name: callable}.

    This maintains backward compatibility with code expecting the old registry format.

    Returns:
        Dict mapping metric names to their wrapped callables
    """
    return {name: metadata.callable for name, metadata in _REGISTRY.items()}


def get_all_metadata() -> dict[str, MetricMetadata]:
    """Return a copy of the full metric registry {name: MetricMetadata}.

    Returns:
        Dict mapping metric names to their full MetricMetadata objects
    """
    return _REGISTRY.copy()
