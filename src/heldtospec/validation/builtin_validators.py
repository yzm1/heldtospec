"""
Built-in validators for common validation patterns.

This module provides standard validators that are automatically registered:
- MinValidator: Check value >= minimum
- MaxValidator: Check value <= maximum
- RangeValidator: Check value is within min-max range
- EqualsValidator: Check value equals expected
"""

from __future__ import annotations

import math
from typing import Any

from .validators import ValidationOutcome


def _coerce_numeric(value: Any) -> float | None:
    """Coerce a value to float, returning None if not possible."""
    if value is None:
        return None

    if isinstance(value, bool):
        # `thresholds._coerce_numeric_value` maps a boolean to 1.0/0.0, and its
        # comment says why: "A boolean metric is the natural way to write 'did
        # this go wrong', and `max: 0` is the natural gate for it... every such
        # threshold was silently skipped - `volume_anomaly` could detect the
        # anomaly, return True, and the run still exited 0." That was finding
        # 200, fixed for thresholds only. This path still returned None, so
        # `MaxValidator(max_value=0).validate("m", True)` came back *skipped*.
        # The two gate paths must not disagree about what a boolean means.
        return 1.0 if value else 0.0

    if isinstance(value, (int, float)):
        return float(value)

    if isinstance(value, str):
        # Skip error messages
        if value.startswith("ERROR:"):
            return None
        try:
            return float(value)
        except ValueError:
            return None

    return None


def _check_bound(name: str, value: Any) -> float:
    """Reject a bound that makes the gate impossible to satisfy or to fail.

    `EqualsValidator` already refused a non-finite `tolerance` (finding 349);
    the same mistake in a *bound* went unchecked, and NaN is the dangerous one -
    every comparison against it is False, so the gate can never pass and says
    nothing about why:

        MinValidator(min_value=nan)  -> outcomes for 0/1/50/1e9: ['failed']
        MaxValidator(max_value=nan)  -> outcomes for 0/1/50/1e9: ['failed']

    Infinity is refused for the reason it is refused there: a bound every value
    satisfies, or that none does, is not a check. `RangeValidator` and
    `ThresholdRuleValidator` already spell "no bound" as `None`.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value}")
    return float(value)


class MinValidator:
    """Validator that checks if value is >= minimum threshold.

    Example:
        validator = MinValidator(min_value=0)
        result = validator.validate("count", -1, {})
        assert result.status == ValidationStatus.FAILED
    """

    def __init__(self, min_value: float) -> None:
        """Initialize with minimum threshold.

        Args:
            min_value: Minimum allowed value (inclusive)
        """
        self.min_value = _check_bound("min_value", min_value)

    @property
    def name(self) -> str:
        """Return validator name."""
        return "min"

    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate that value >= min_value.

        Args:
            metric_name: Name of the metric
            value: Metric value to validate
            context: Additional context

        Returns:
            ValidationOutcome with pass/fail result
        """
        numeric_value = _coerce_numeric(value)

        if numeric_value is None:
            return ValidationOutcome.skipped(
                f"Cannot validate non-numeric value: {value}"
            )

        if numeric_value >= self.min_value:
            return ValidationOutcome.passed()

        return ValidationOutcome.failed(
            f"{metric_name} value {numeric_value} is below minimum {self.min_value}",
            expected=f">= {self.min_value}",
            actual=numeric_value,
        )


class MaxValidator:
    """Validator that checks if value is <= maximum threshold.

    Example:
        validator = MaxValidator(max_value=100)
        result = validator.validate("percentage", 150, {})
        assert result.status == ValidationStatus.FAILED
    """

    def __init__(self, max_value: float) -> None:
        """Initialize with maximum threshold.

        Args:
            max_value: Maximum allowed value (inclusive)
        """
        self.max_value = _check_bound("max_value", max_value)

    @property
    def name(self) -> str:
        """Return validator name."""
        return "max"

    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate that value <= max_value.

        Args:
            metric_name: Name of the metric
            value: Metric value to validate
            context: Additional context

        Returns:
            ValidationOutcome with pass/fail result
        """
        numeric_value = _coerce_numeric(value)

        if numeric_value is None:
            return ValidationOutcome.skipped(
                f"Cannot validate non-numeric value: {value}"
            )

        if numeric_value <= self.max_value:
            return ValidationOutcome.passed()

        return ValidationOutcome.failed(
            f"{metric_name} value {numeric_value} exceeds maximum {self.max_value}",
            expected=f"<= {self.max_value}",
            actual=numeric_value,
        )


class RangeValidator:
    """Validator that checks if value is within a range [min, max].

    Example:
        validator = RangeValidator(min_value=0, max_value=100)
        result = validator.validate("score", 50, {})
        assert result.status == ValidationStatus.PASSED
    """

    def __init__(
        self,
        min_value: float | None = None,
        max_value: float | None = None,
    ) -> None:
        """Initialize with range bounds.

        Args:
            min_value: Minimum allowed value (inclusive), or None for no lower bound
            max_value: Maximum allowed value (inclusive), or None for no upper bound
        """
        if min_value is None and max_value is None:
            raise ValueError("At least one of min_value or max_value must be specified")

        self.min_value = (
            None if min_value is None else _check_bound("min_value", min_value)
        )
        self.max_value = (
            None if max_value is None else _check_bound("max_value", max_value)
        )
        if (
            self.min_value is not None
            and self.max_value is not None
            and self.min_value > self.max_value
        ):
            raise ValueError(
                f"min_value ({self.min_value}) is greater than max_value "
                f"({self.max_value}), so no value can satisfy this range"
            )

    @property
    def name(self) -> str:
        """Return validator name."""
        return "range"

    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate that value is within [min_value, max_value].

        Args:
            metric_name: Name of the metric
            value: Metric value to validate
            context: Additional context

        Returns:
            ValidationOutcome with pass/fail result
        """
        numeric_value = _coerce_numeric(value)

        if numeric_value is None:
            return ValidationOutcome.skipped(
                f"Cannot validate non-numeric value: {value}"
            )

        if self.min_value is not None and numeric_value < self.min_value:
            return ValidationOutcome.failed(
                f"{metric_name} value {numeric_value} is below minimum {self.min_value}",
                expected=self._range_str(),
                actual=numeric_value,
            )

        if self.max_value is not None and numeric_value > self.max_value:
            return ValidationOutcome.failed(
                f"{metric_name} value {numeric_value} exceeds maximum {self.max_value}",
                expected=self._range_str(),
                actual=numeric_value,
            )

        return ValidationOutcome.passed()

    def _range_str(self) -> str:
        """Format range as string for error messages."""
        if self.min_value is not None and self.max_value is not None:
            return f"[{self.min_value}, {self.max_value}]"
        elif self.min_value is not None:
            return f">= {self.min_value}"
        else:
            return f"<= {self.max_value}"


class EqualsValidator:
    """Validator that checks if value equals expected value.

    Supports optional tolerance for floating-point comparison.

    Example:
        validator = EqualsValidator(expected=100, tolerance=0.01)
        result = validator.validate("count", 100.005, {})
        assert result.status == ValidationStatus.PASSED
    """

    def __init__(
        self,
        expected: float,
        tolerance: float = 0.0,
    ) -> None:
        """Initialize with expected value and optional tolerance.

        Args:
            expected: Expected value
            tolerance: Allowed deviation from expected (default 0 = exact match)
        """
        if not math.isfinite(tolerance) or tolerance < 0:
            raise ValueError(
                f"tolerance must be a finite non-negative number, got {tolerance}"
            )
        self.expected = expected
        self.tolerance = tolerance

    @property
    def name(self) -> str:
        """Return validator name."""
        return "equals"

    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate that value equals expected (within tolerance).

        Args:
            metric_name: Name of the metric
            value: Metric value to validate
            context: Additional context

        Returns:
            ValidationOutcome with pass/fail result
        """
        numeric_value = _coerce_numeric(value)

        if numeric_value is None:
            return ValidationOutcome.skipped(
                f"Cannot validate non-numeric value: {value}"
            )

        if abs(numeric_value - self.expected) <= self.tolerance:
            return ValidationOutcome.passed()

        expected_str = str(self.expected)
        if self.tolerance > 0:
            expected_str = f"{self.expected} ± {self.tolerance}"

        return ValidationOutcome.failed(
            f"{metric_name} value {numeric_value} does not equal {expected_str}",
            expected=expected_str,
            actual=numeric_value,
        )


class ThresholdRuleValidator:
    """Validator that wraps ThresholdRule (min/max/eq) for the Validator protocol.

    This provides backward compatibility with existing ThresholdRule configs
    while enabling the new pluggable validator architecture.

    Example:
        # From a ThresholdRule config
        from heldtospec.config import ThresholdRule
        rule = ThresholdRule(min=0, max=100)
        validator = ThresholdRuleValidator.from_rule(rule)

        # Direct construction
        validator = ThresholdRuleValidator(min_value=0, max_value=100)
        result = validator.validate("score", 50, {})
    """

    def __init__(
        self,
        min_value: float | None = None,
        max_value: float | None = None,
        eq_value: float | None = None,
    ) -> None:
        """Initialize with threshold values.

        Args:
            min_value: Minimum allowed value (inclusive)
            max_value: Maximum allowed value (inclusive)
            eq_value: Exact value required (checked first if set)
        """
        self.min_value = (
            None if min_value is None else _check_bound("min_value", min_value)
        )
        self.max_value = (
            None if max_value is None else _check_bound("max_value", max_value)
        )
        self.eq_value = None if eq_value is None else _check_bound("eq_value", eq_value)

    @classmethod
    def from_rule(cls, rule: ThresholdRule) -> ThresholdRuleValidator:
        """Create a ThresholdRuleValidator from a ThresholdRule model.

        Args:
            rule: ThresholdRule pydantic model

        Returns:
            Configured ThresholdRuleValidator instance
        """
        return cls(
            min_value=rule.min,
            max_value=rule.max,
            eq_value=rule.eq,
        )

    @property
    def name(self) -> str:
        """Return validator name."""
        return "threshold"

    def validate(
        self,
        metric_name: str,
        value: Any,
        context: dict[str, Any],
    ) -> ValidationOutcome:
        """Validate value against min, max, and eq thresholds.

        Validation order:
        1. Check eq (exact match) if set
        2. Check min (lower bound) if set
        3. Check max (upper bound) if set

        Args:
            metric_name: Name of the metric
            value: Metric value to validate
            context: Additional context (e.g., column name)

        Returns:
            ValidationOutcome with pass/fail result
        """
        numeric_value = _coerce_numeric(value)

        if numeric_value is None:
            return ValidationOutcome.skipped(
                f"Cannot validate non-numeric value: {value}"
            )

        # Check eq first (if set, it must match exactly)
        if self.eq_value is not None and numeric_value != self.eq_value:
            return ValidationOutcome.failed(
                f"{metric_name} value {numeric_value} does not equal {self.eq_value}",
                expected=f"== {self.eq_value}",
                actual=numeric_value,
            )

        # Check min bound
        if self.min_value is not None and numeric_value < self.min_value:
            return ValidationOutcome.failed(
                f"{metric_name} value {numeric_value} is below minimum {self.min_value}",
                expected=f">= {self.min_value}",
                actual=numeric_value,
            )

        # Check max bound
        if self.max_value is not None and numeric_value > self.max_value:
            return ValidationOutcome.failed(
                f"{metric_name} value {numeric_value} exceeds maximum {self.max_value}",
                expected=f"<= {self.max_value}",
                actual=numeric_value,
            )

        return ValidationOutcome.passed()


# Type hint import for ThresholdRule (avoid circular import at runtime)
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from heldtospec.config import ThresholdRule
