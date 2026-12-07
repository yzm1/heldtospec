"""
Validator protocol and base classes for extensible validation rules.

This module provides an extensible architecture for metric result validation:
- `Validator` protocol defines the interface for all validators
- `register_validator` decorator for registering custom validators
- Built-in validators for common checks (threshold, range, etc.)

Example:
    from heldtospec.validation.validators import Validator, register_validator

    @register_validator("within_percentage")
    class WithinPercentageValidator:
        '''Validates value is within X% of a baseline.'''

        def __init__(self, baseline: float, tolerance_pct: float = 5.0):
            self.baseline = baseline
            self.tolerance_pct = tolerance_pct

        @property
        def name(self) -> str:
            return "within_percentage"

        def validate(
            self,
            metric_name: str,
            value: Any,
            context: dict[str, Any],
        ) -> ValidationOutcome:
            if value is None:
                return ValidationOutcome.skipped("No value to validate")

            tolerance = abs(self.baseline * self.tolerance_pct / 100)
            if abs(value - self.baseline) <= tolerance:
                return ValidationOutcome.passed()

            return ValidationOutcome.failed(
                f"Value {value} is not within {self.tolerance_pct}% of {self.baseline}"
            )
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Protocol, runtime_checkable

from ..log import logger

__all__ = [
    "Validator",
    "ValidationOutcome",
    "ValidationStatus",
    "ValidatorRegistry",
    "get_validator",
    "register_validator",
    "get_default_validator_registry",
    "reset_validator_registry",
    "validate_results",
]


class ValidationStatus(str, Enum):
    """Status of a validation check."""

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


@dataclass(frozen=True)
class ValidationOutcome:
    """Result of a single validation check.

    Attributes:
        status: Outcome status (passed, failed, skipped, error)
        message: Optional message explaining the outcome
        expected: Expected value/condition for comparison
        actual: Actual value that was validated
        metadata: Additional context about the validation
    """

    status: ValidationStatus
    message: str | None = None
    expected: Any = None
    actual: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def passed(cls, message: str | None = None) -> ValidationOutcome:
        """Create a passed validation outcome."""
        return cls(status=ValidationStatus.PASSED, message=message)

    @classmethod
    def failed(
        cls,
        message: str,
        expected: Any = None,
        actual: Any = None,
    ) -> ValidationOutcome:
        """Create a failed validation outcome."""
        return cls(
            status=ValidationStatus.FAILED,
            message=message,
            expected=expected,
            actual=actual,
        )

    @classmethod
    def skipped(cls, message: str) -> ValidationOutcome:
        """Create a skipped validation outcome."""
        return cls(status=ValidationStatus.SKIPPED, message=message)

    @classmethod
    def error(cls, message: str) -> ValidationOutcome:
        """Create an error validation outcome."""
        return cls(status=ValidationStatus.ERROR, message=message)

    @property
    def is_success(self) -> bool:
        """Return True if validation passed or was skipped."""
        return self.status in (ValidationStatus.PASSED, ValidationStatus.SKIPPED)


@runtime_checkable
class Validator(Protocol):
    """Protocol for metric result validators.

    Validators check metric results against expected conditions and
    produce validation outcomes (passed, failed, skipped, error).

    Implement this protocol to create custom validators for:
    - Threshold checks (min, max, equals)
    - Statistical tests (p-value, confidence intervals)
    - Comparison against baseline values
    - Custom business rules

    Example:
        class ThresholdValidator:
            def __init__(self, min_val=None, max_val=None):
                self.min_val = min_val
                self.max_val = max_val

            @property
            def name(self) -> str:
                return "threshold"

            def validate(
                self,
                metric_name: str,
                value: Any,
                context: dict[str, Any],
            ) -> ValidationOutcome:
                ...
    """

    @property
    def name(self) -> str:
        """Return the validator's unique name."""
        ...

    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate a metric result.

        Args:
            metric_name: Name of the metric being validated
            value: The metric's computed value
            context: Additional context: column, source, scope, and
                task_name when the result row names its task

        Returns:
            ValidationOutcome indicating success, failure, or skip.
        """
        ...


# Type alias for validator factory functions
ValidatorFactory = type[Validator]


class ValidatorRegistry:
    """Registry for validator factories.

    Manages registration and lookup of validator classes by name.
    Validators are registered as factories (classes) that can be
    instantiated with configuration parameters.

    Example:
        registry = ValidatorRegistry()
        registry.register("threshold", ThresholdValidator)

        validator = registry.create("threshold", min_val=0, max_val=100)
    """

    def __init__(self) -> None:
        """Initialize an empty registry."""
        self._validators: dict[str, ValidatorFactory] = {}

    def register(self, name: str, validator_class: ValidatorFactory) -> None:
        """Register a validator class.

        Re-registering a name **replaces** the previous validator and logs a
        warning. This docstring used to promise `Raises: ValueError: If name is
        already registered`, which never happened - a plugin author relying on
        that to detect a name collision got a silent overwrite instead. Replace
        is the useful behaviour (it lets a plugin override a built-in), so the
        contract is documented rather than changed.

        Args:
            name: Unique name for the validator
            validator_class: Validator class (factory)
        """
        if name in self._validators:
            logger.warning("Overwriting existing validator: %s", name)

        self._validators[name] = validator_class
        logger.debug("Registered validator: %s", name)

    def unregister(self, name: str) -> bool:
        """Unregister a validator by name.

        Args:
            name: Validator name to remove

        Returns:
            True if validator was found and removed.
        """
        if name in self._validators:
            del self._validators[name]
            logger.debug("Unregistered validator: %s", name)
            return True
        return False

    def get(self, name: str) -> ValidatorFactory | None:
        """Get a validator class by name.

        Args:
            name: Validator name

        Returns:
            Validator class or None if not found.
        """
        return self._validators.get(name)

    def create(self, name: str, **kwargs: Any) -> Validator:
        """Create a validator instance by name with parameters.

        Args:
            name: Validator name
            **kwargs: Parameters to pass to validator constructor

        Returns:
            Instantiated validator

        Raises:
            KeyError: If validator name not found
        """
        if name not in self._validators:
            available = ", ".join(sorted(self._validators.keys()))
            raise KeyError(
                f"Unknown validator '{name}'. Available: {available or 'none'}"
            )

        validator_class = self._validators[name]
        return validator_class(**kwargs)

    def list_validators(self) -> list[str]:
        """List all registered validator names.

        Returns:
            Sorted list of validator names.
        """
        return sorted(self._validators.keys())

    def clear(self) -> None:
        """Clear all registered validators."""
        self._validators.clear()


# Global default registry
_default_registry: ValidatorRegistry | None = None


def get_default_validator_registry() -> ValidatorRegistry:
    """Get the default global validator registry.

    Creates the registry on first access (lazy initialization).

    Returns:
        The global ValidatorRegistry instance.
    """
    global _default_registry
    if _default_registry is None:
        _default_registry = ValidatorRegistry()
        # Register built-in validators
        _register_builtin_validators(_default_registry)
    return _default_registry


def reset_validator_registry() -> None:
    """Reset the global validator registry.

    Useful for testing to ensure clean state between tests.
    """
    global _default_registry
    _default_registry = None


def register_validator(
    name: str,
) -> Callable[[ValidatorFactory], ValidatorFactory]:
    """Decorator to register a validator class with the global registry.

    Args:
        name: Unique name for the validator

    Returns:
        Decorator function

    Example:
        @register_validator("threshold")
        class ThresholdValidator:
            def __init__(self, min_val=None, max_val=None):
                self.min_val = min_val
                self.max_val = max_val

            @property
            def name(self) -> str:
                return "threshold"

            def validate(self, metric_name, value, context):
                ...
    """

    def decorator(cls: ValidatorFactory) -> ValidatorFactory:
        get_default_validator_registry().register(name, cls)
        return cls

    return decorator


def get_validator(name: str, **kwargs: Any) -> Validator:
    """Get a validator instance from the global registry.

    Args:
        name: Validator name
        **kwargs: Parameters for validator constructor

    Returns:
        Validator instance

    Raises:
        KeyError: If validator name not found
    """
    return get_default_validator_registry().create(name, **kwargs)


def _register_builtin_validators(registry: ValidatorRegistry) -> None:
    """Register built-in validators with the given registry."""
    # Import here to avoid circular imports
    from .builtin_validators import (
        EqualsValidator,
        MaxValidator,
        MinValidator,
        RangeValidator,
        ThresholdRuleValidator,
    )

    registry.register("min", MinValidator)
    registry.register("max", MaxValidator)
    registry.register("equals", EqualsValidator)
    registry.register("range", RangeValidator)
    registry.register("threshold", ThresholdRuleValidator)


def validate_results(
    results: list[dict[str, Any]],
    validators: dict[str, Validator],
    column_validators: dict[str, dict[str, Validator]] | None = None,
) -> list[tuple[dict[str, Any], ValidationOutcome]]:
    """Validate metric results using the Validator protocol.

    This is the new API for validating metric results with pluggable validators.
    It provides more flexibility than the legacy check_thresholds() function.

    Args:
        results: List of metric result dicts with 'metric', 'value', 'column' keys
        validators: Dict mapping metric names to Validator instances
        column_validators: Optional dict of column-specific validators
                          {column_name: {metric_name: Validator}}

    Returns:
        List of (result_dict, ValidationOutcome) tuples

    Example:
        from heldtospec.validation import get_validator, validate_results

        validators = {
            "null_count": get_validator("max", max_value=0),
            "row_count": get_validator("min", min_value=1000),
        }

        results = [
            {"metric": "null_count", "value": 5, "column": "email"},
            {"metric": "row_count", "value": 1500},
        ]

        outcomes = validate_results(results, validators)
        for result, outcome in outcomes:
            if not outcome.is_success:
                print(f"FAIL: {result['metric']} - {outcome.message}")
    """
    if column_validators is None:
        column_validators = {}

    outcomes: list[tuple[dict[str, Any], ValidationOutcome]] = []

    for result in results:
        metric_name = result.get("metric")
        if not isinstance(metric_name, str) or not metric_name:
            continue

        column_name = result.get("column")
        if not isinstance(column_name, str):
            column_name = None

        # Find the validator for this metric
        validator: Validator | None = None

        # Check column-specific validators first
        if column_name and column_name in column_validators:
            validator = column_validators[column_name].get(metric_name)

        # Fall back to global validators
        if validator is None:
            validator = validators.get(metric_name)

        # No validator configured for this metric - skip
        if validator is None:
            continue

        # Get value and context
        value = result.get("value")
        context: dict[str, Any] = {
            "column": column_name,
            "source": result.get("source"),
            "scope": result.get("scope"),
        }
        # The task the row came from, so a stateful validator can tell two
        # tasks running the same metric apart. Left out rather than None when
        # the row has none, so `context.get("task_name", default)` still works.
        task_name = result.get("task_name")
        if isinstance(task_name, str) and task_name:
            context["task_name"] = task_name

        # Run validation
        try:
            outcome = validator.validate(metric_name, value, context)
        except Exception as e:
            outcome = ValidationOutcome.error(f"Validation error: {e}")

        outcomes.append((result, outcome))

    return outcomes
