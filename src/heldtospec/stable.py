"""HeldToSpec Stable API - Forward-compatible public interface.

This module provides a stable, version-independent API for HeldToSpec.
Functions and classes exported here maintain backward compatibility
across minor and patch versions within the same major version.

The stable API is designed for:
- Library integration (embedding HeldToSpec in other tools)
- Long-running applications that can't tolerate breaking changes
- Plugins that need forward compatibility guarantees

API Versioning:
- STABLE_API_VERSION = "1.0" - Current stable API version
- See docs/API_VERSIONING.md for compatibility commitments
- Breaking changes will only occur in major version bumps (1.0, 2.0, etc.)

Example:
    >>> from heldtospec.stable import validate, ValidationResult
    >>> result = validate("config.yaml")  # doctest: +SKIP
    >>> if not result.passed:  # doctest: +SKIP
    ...     print(f"Validation failed with {len(result.violations)} violations")

Stability:
    Every name below is re-exported from HeldToSpec's internals, so the objects you
    receive from `validate()` and the exceptions HeldToSpec raises are exactly the
    types exported here - `isinstance()` and `except` behave as documented.

    - ``validate``, ``validate_config``, ``register`` - signature and behavior
      stable within API version 1.x.
    - ``ValidationResult`` - public attributes (``passed``, ``status``,
      ``results``, ``records``, ``violations``, ``exit_code``, ``config``,
      ``validation_exit_code``, ``config_identity``, ``metadata``, ``task_outcomes``,
      ``action_outcomes`` and ``schema_version``) and methods
      (``from_pipeline()``, ``record_action()``, ``to_dict()``, ``to_json()``)
      stable within 1.x; internal implementation may change.
    - ``RootConfig`` - public attributes stable within 1.x; new optional
      attributes may be added.
    - ``HeldToSpecError`` - exception hierarchy stable within 1.x. Every error
      HeldToSpec raises derives from it, so ``except HeldToSpecError:`` catches all.
    - ``ExitCode`` - existing codes will not change within 1.x; new codes may
      be added. An ``enum.IntEnum``, so values remain process-compatible ints.
    - ``MetricResult`` - attributes (``value``, ``error``, ``details``) stable
      within 1.x.

Note:
    For the most up-to-date features, use the main `heldtospec` API.
    The stable API may lag behind in feature adoption for compatibility.
"""

from pathlib import Path
from typing import Any, Callable, TypeVar, cast

from .api import ValidationResult as _ValidationResult
from .api import validate as _validate
from .api import validate_config as _validate_config
from .config import RootConfig as _RootConfig
from .errors import ExitCode as _ExitCode
from .errors import HeldToSpecError as _HeldToSpecError
from .metric_result import MetricResult as _MetricResult
from .registry import register as _register

_MetricCallable = TypeVar("_MetricCallable", bound=Callable[..., Any])

__all__ = [
    # API versioning
    "STABLE_API_VERSION",
    # Core validation functions
    "validate",
    "validate_config",
    # Result types
    "ValidationResult",
    # Configuration
    "RootConfig",
    # Error types
    "HeldToSpecError",
    "ExitCode",
    # Custom metrics
    "MetricResult",
    "register",
]

# Stable API version - only incremented on breaking changes
STABLE_API_VERSION = "1.0"


# ============================================================================
# Validation Functions
# ============================================================================


def validate(
    config: str | Path | _RootConfig,
    validate_config_only: bool = False,
) -> _ValidationResult:
    """Run HeldToSpec validation on a configuration.

    This is the primary entry point for programmatic validation.

    Args:
        config: Path to a YAML config file, or a RootConfig object
        validate_config_only: If True, only validate the config without
            running actual metric evaluation

    Returns:
        ValidationResult containing all metric results and violation information

    Raises:
        HeldToSpecError: If an error occurs during validation
        ConfigError: If the configuration is invalid

    Example:
        >>> result = validate("config.yaml")  # doctest: +SKIP
        >>> if not result.passed:  # doctest: +SKIP
        ...     for v in result.violations:
        ...         print(f"{v['metric']}: {v['value']} violated {v['threshold']}")

    Stability:
        Signature and behavior guaranteed stable within API version 1.x
    """
    return _validate(config=config, validate_config_only=validate_config_only)


def validate_config(config: str | Path | _RootConfig) -> bool:
    """Validate a configuration without running metrics.

    This is a convenience function that wraps `validate(validate_config_only=True)`.

    Args:
        config: Path to a YAML config file, or a RootConfig object

    Returns:
        True if configuration is valid

    Raises:
        ConfigError: If configuration is invalid

    Example:
        >>> if validate_config("config.yaml"):  # doctest: +SKIP
        ...     print("Config is valid")

    Stability:
        Signature and behavior guaranteed stable within API version 1.x
    """
    return _validate_config(config=config)


# ============================================================================
# Re-exported Types
# ============================================================================
#
# These are aliases, deliberately - NOT subclasses.
#
# They were once declared as `class ValidationResult(_ValidationResult): pass`,
# which inverted the relationship the stable API needs. HeldToSpec raises and
# returns the *internal* types, so a subclass declared here matches none of
# them: `isinstance(validate(...), ValidationResult)` was always False, and
# `except HeldToSpecError:` written against this module caught nothing HeldToSpec
# actually raises - the exception escaped and crashed the caller instead.
#
# An alias is what a re-export facade should be. The stability guarantee is
# about these *names* remaining importable with unchanged semantics, which an
# alias delivers exactly; a subclass only shadows them with a type that never
# appears at runtime. Per-class documentation lives on the internal types, so
# `help()` describes the object you are actually handed.

#: Result of running HeldToSpec validation.
#:
#: Attributes: ``passed``, ``results`` (Polars DataFrame), ``violations``,
#: ``exit_code``, ``config``. Methods: ``to_dict()``, ``to_json()``.
#:
#: Stability: public attributes and methods stable within API version 1.x;
#: internal implementation may change.
ValidationResult = _ValidationResult

#: HeldToSpec configuration root model.
#:
#: Stability: public attributes stable within API version 1.x. New optional
#: attributes may be added.
RootConfig = _RootConfig

#: Base exception for all HeldToSpec errors.
#:
#: Every error HeldToSpec raises derives from this, so ``except HeldToSpecError:``
#: catches all of them.
#:
#: Stability: exception hierarchy stable within API version 1.x.
HeldToSpecError = _HeldToSpecError

#: Exit codes for the CLI and for validation.
#:
#: An ``enum.IntEnum``: compare with ``==`` and pass directly to ``sys.exit()``.
#:
#: Stability: existing codes will not change within API version 1.x. New codes
#: may be added.
ExitCode = _ExitCode

#: Result of a single metric computation.
#:
#: Attributes: ``value`` (the computed value, any type), ``error`` (message if
#: the metric failed), ``details`` (optional dict of extra information).
#:
#: Stability: attributes stable within API version 1.x.
MetricResult = _MetricResult


def register(
    *,
    description: str | None = None,
    parameters: dict[str, dict[str, Any]] | None = None,
    **kwargs: Any,
) -> Callable[[_MetricCallable], _MetricCallable]:
    """Register a custom metric function.

    This decorator registers a function as a HeldToSpec metric.

    Args:
        description: Human-readable description of the metric
        parameters: Dictionary defining metric parameters
        **kwargs: Additional registration options

    Returns:
        Decorator function

    Example:
        A plain block deliberately. The example works, but `register` mutates
        the process-wide metric registry, and a docstring example must not
        leave a metric behind for everything that runs after it -- this
        repository already has tests that fail on the registry's size.

        .. code-block:: python

            @register(description="Count null values")
            def custom_null_count(df: pl.LazyFrame) -> MetricResult:
                null_count = df.null_count().sum().collect().item()
                return MetricResult(value=null_count)

            custom_null_count(pl.LazyFrame({"a": [1, None, 3]})).value
            # -> 1

        `heldtospec.testing.register_test_metric` is the version for tests: it
        returns a callable that removes the registration again.

    Stability:
        Decorator signature guaranteed stable within API version 1.x
        Parameter schema may be extended but existing fields won't change
    """
    return cast(
        Callable[[_MetricCallable], _MetricCallable],
        _register(description=description, parameters=parameters, **kwargs),
    )


# ============================================================================
# Deprecation Warnings
# ============================================================================

# Future deprecated APIs will be documented here with migration paths
# Example:
# @deprecated(version="0.4.0", alternative="new_function")
# def old_function(): ...
