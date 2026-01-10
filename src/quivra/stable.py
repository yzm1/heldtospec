"""Quivra Stable API - Forward-compatible public interface.

This module provides a stable, version-independent API for Quivra.
Functions and classes exported here maintain backward compatibility
across minor and patch versions within the same major version.

The stable API is designed for:
- Library integration (embedding Quivra in other tools)
- Long-running applications that can't tolerate breaking changes
- Plugins that need forward compatibility guarantees

API Versioning:
- STABLE_API_VERSION = "1.0" - Current stable API version
- Compatible with Quivra 0.3.x and future 0.x releases
- Breaking changes will only occur in major version bumps (1.0, 2.0, etc.)

Example:
    >>> from quivra.stable import validate, ValidationResult
    >>> result = validate("config.yaml")
    >>> if not result.passed:
    ...     print(f"Validation failed with {len(result.violations)} violations")

Note:
    For the most up-to-date features, use the main `quivra` API.
    The stable API may lag behind in feature adoption for compatibility.
"""

from pathlib import Path
from typing import Any

import polars as pl

from .api import ValidationResult as _ValidationResult
from .api import validate as _validate
from .api import validate_config as _validate_config
from .config import RootConfig as _RootConfig
from .errors import ExitCode as _ExitCode
from .errors import QuivraError as _QuivraError
from .metric_result import MetricResult as _MetricResult
from .registry import register as _register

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
    "QuivraError",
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
    """Run Quivra validation on a configuration.

    This is the primary entry point for programmatic validation.

    Args:
        config: Path to a YAML config file, or a RootConfig object
        validate_config_only: If True, only validate the config without
            running actual metric evaluation

    Returns:
        ValidationResult containing all metric results and violation information

    Raises:
        QuivraError: If an error occurs during validation
        ConfigError: If the configuration is invalid

    Example:
        >>> result = validate("config.yaml")
        >>> if not result.passed:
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
        >>> if validate_config("config.yaml"):
        ...     print("Config is valid")

    Stability:
        Signature and behavior guaranteed stable within API version 1.x
    """
    return _validate_config(config=config)


# ============================================================================
# Result Types
# ============================================================================


class ValidationResult(_ValidationResult):
    """Result of running Quivra validation.

    This class wraps the internal ValidationResult to provide a stable interface.

    Attributes:
        passed: True if all thresholds passed (no violations)
        results: Polars DataFrame with all metric results
        violations: List of threshold violation dictionaries
        exit_code: Exit code (0 = success, non-zero = issues)
        config: The resolved RootConfig that was validated

    Methods:
        to_dict(): Convert results to a dictionary
        to_json(): Convert results to JSON string

    Example:
        >>> result = validate("config.yaml")
        >>> print(f"Passed: {result.passed}")
        >>> print(f"Violations: {len(result.violations)}")

    Stability:
        Public attributes and methods guaranteed stable within API version 1.x
        Internal implementation may change
    """

    pass  # Inherits all methods from _ValidationResult


# ============================================================================
# Configuration
# ============================================================================


class RootConfig(_RootConfig):
    """Quivra configuration root model.

    This class wraps the internal RootConfig to provide a stable interface.

    Stability:
        Public attributes guaranteed stable within API version 1.x
        New optional attributes may be added
    """

    pass  # Inherits all configuration from _RootConfig


# ============================================================================
# Error Types
# ============================================================================


class QuivraError(_QuivraError):
    """Base exception for all Quivra errors.

    Stability:
        Exception hierarchy guaranteed stable within API version 1.x
    """

    pass


class ExitCode(_ExitCode):
    """Exit codes for CLI and validation.

    Stability:
        Enum values guaranteed stable within API version 1.x
        New codes may be added but existing codes will not change
    """

    pass


# ============================================================================
# Custom Metrics
# ============================================================================


class MetricResult(_MetricResult):
    """Result of a single metric computation.

    Attributes:
        value: The computed metric value (can be any type)
        error: Error message if metric failed
        details: Optional dictionary with additional information

    Example:
        >>> return MetricResult(value=0.95, details={"threshold": 0.9})

    Stability:
        Attributes guaranteed stable within API version 1.x
    """

    pass


def register(
    *,
    description: str | None = None,
    parameters: dict[str, dict[str, Any]] | None = None,
    **kwargs: Any,
):
    """Register a custom metric function.

    This decorator registers a function as a Quivra metric.

    Args:
        description: Human-readable description of the metric
        parameters: Dictionary defining metric parameters
        **kwargs: Additional registration options

    Returns:
        Decorator function

    Example:
        >>> @register(description="Count null values")
        >>> def custom_null_count(df: pl.LazyFrame) -> MetricResult:
        ...     null_count = df.null_count().sum().collect().item()
        ...     return MetricResult(value=null_count)

    Stability:
        Decorator signature guaranteed stable within API version 1.x
        Parameter schema may be extended but existing fields won't change
    """
    return _register(description=description, parameters=parameters, **kwargs)


# ============================================================================
# Deprecation Warnings
# ============================================================================

# Future deprecated APIs will be documented here with migration paths
# Example:
# @deprecated(version="0.4.0", alternative="new_function")
# def old_function(): ...
