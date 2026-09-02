"""Tests for the validators module."""

from __future__ import annotations

import pytest

from heldtospec.config import ThresholdRule
from heldtospec.validation.builtin_validators import (
    EqualsValidator,
    MaxValidator,
    MinValidator,
    RangeValidator,
    ThresholdRuleValidator,
)
from heldtospec.validation.validators import (
    ValidationOutcome,
    ValidationStatus,
    Validator,
    ValidatorRegistry,
    get_default_validator_registry,
    get_validator,
    register_validator,
    reset_validator_registry,
    validate_results,
)

# ============================================================================
# ValidationOutcome Tests
# ============================================================================


class TestValidationOutcome:
    """Tests for ValidationOutcome dataclass."""

    def test_passed(self) -> None:
        """Test creating a passed outcome."""
        outcome = ValidationOutcome.passed("All good")
        assert outcome.status == ValidationStatus.PASSED
        assert outcome.message == "All good"
        assert outcome.is_success is True

    def test_failed(self) -> None:
        """Test creating a failed outcome."""
        outcome = ValidationOutcome.failed(
            "Value too high",
            expected="<= 100",
            actual=150,
        )
        assert outcome.status == ValidationStatus.FAILED
        assert outcome.message == "Value too high"
        assert outcome.expected == "<= 100"
        assert outcome.actual == 150
        assert outcome.is_success is False

    def test_skipped(self) -> None:
        """Test creating a skipped outcome."""
        outcome = ValidationOutcome.skipped("No value to check")
        assert outcome.status == ValidationStatus.SKIPPED
        assert outcome.message == "No value to check"
        assert outcome.is_success is True

    def test_error(self) -> None:
        """Test creating an error outcome."""
        outcome = ValidationOutcome.error("Validation crashed")
        assert outcome.status == ValidationStatus.ERROR
        assert outcome.message == "Validation crashed"
        assert outcome.is_success is False


# ============================================================================
# MinValidator Tests
# ============================================================================


class TestMinValidator:
    """Tests for MinValidator."""

    def test_passes_when_above_min(self) -> None:
        """Value above minimum should pass."""
        validator = MinValidator(min_value=0)
        outcome = validator.validate("count", 10, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_passes_when_equals_min(self) -> None:
        """Value equal to minimum should pass."""
        validator = MinValidator(min_value=0)
        outcome = validator.validate("count", 0, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_fails_when_below_min(self) -> None:
        """Value below minimum should fail."""
        validator = MinValidator(min_value=0)
        outcome = validator.validate("count", -5, {})
        assert outcome.status == ValidationStatus.FAILED
        assert "below minimum" in outcome.message

    def test_skips_non_numeric(self) -> None:
        """Non-numeric values should be skipped."""
        validator = MinValidator(min_value=0)
        outcome = validator.validate("name", "hello", {})
        assert outcome.status == ValidationStatus.SKIPPED

    def test_skips_none(self) -> None:
        """None values should be skipped."""
        validator = MinValidator(min_value=0)
        outcome = validator.validate("count", None, {})
        assert outcome.status == ValidationStatus.SKIPPED

    def test_name_property(self) -> None:
        """Name property should return 'min'."""
        validator = MinValidator(min_value=0)
        assert validator.name == "min"


# ============================================================================
# MaxValidator Tests
# ============================================================================


class TestMaxValidator:
    """Tests for MaxValidator."""

    def test_passes_when_below_max(self) -> None:
        """Value below maximum should pass."""
        validator = MaxValidator(max_value=100)
        outcome = validator.validate("percentage", 50, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_passes_when_equals_max(self) -> None:
        """Value equal to maximum should pass."""
        validator = MaxValidator(max_value=100)
        outcome = validator.validate("percentage", 100, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_fails_when_above_max(self) -> None:
        """Value above maximum should fail."""
        validator = MaxValidator(max_value=100)
        outcome = validator.validate("percentage", 150, {})
        assert outcome.status == ValidationStatus.FAILED
        assert "exceeds maximum" in outcome.message

    def test_skips_non_numeric(self) -> None:
        """Non-numeric values should be skipped."""
        validator = MaxValidator(max_value=100)
        outcome = validator.validate("value", "high", {})
        assert outcome.status == ValidationStatus.SKIPPED

    def test_name_property(self) -> None:
        """Name property should return 'max'."""
        validator = MaxValidator(max_value=100)
        assert validator.name == "max"


# ============================================================================
# RangeValidator Tests
# ============================================================================


class TestRangeValidator:
    """Tests for RangeValidator."""

    def test_passes_within_range(self) -> None:
        """Value within range should pass."""
        validator = RangeValidator(min_value=0, max_value=100)
        outcome = validator.validate("score", 50, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_passes_at_boundaries(self) -> None:
        """Values at boundaries should pass."""
        validator = RangeValidator(min_value=0, max_value=100)

        assert validator.validate("score", 0, {}).status == ValidationStatus.PASSED
        assert validator.validate("score", 100, {}).status == ValidationStatus.PASSED

    def test_fails_below_min(self) -> None:
        """Value below minimum should fail."""
        validator = RangeValidator(min_value=0, max_value=100)
        outcome = validator.validate("score", -10, {})
        assert outcome.status == ValidationStatus.FAILED
        assert "below minimum" in outcome.message

    def test_fails_above_max(self) -> None:
        """Value above maximum should fail."""
        validator = RangeValidator(min_value=0, max_value=100)
        outcome = validator.validate("score", 150, {})
        assert outcome.status == ValidationStatus.FAILED
        assert "exceeds maximum" in outcome.message

    def test_min_only(self) -> None:
        """Range with only min_value should work."""
        validator = RangeValidator(min_value=0)
        assert validator.validate("val", 100, {}).status == ValidationStatus.PASSED
        assert validator.validate("val", -1, {}).status == ValidationStatus.FAILED

    def test_max_only(self) -> None:
        """Range with only max_value should work."""
        validator = RangeValidator(max_value=100)
        assert validator.validate("val", -1000, {}).status == ValidationStatus.PASSED
        assert validator.validate("val", 101, {}).status == ValidationStatus.FAILED

    def test_requires_at_least_one_bound(self) -> None:
        """Should raise if neither min nor max provided."""
        with pytest.raises(ValueError, match="At least one"):
            RangeValidator()

    def test_name_property(self) -> None:
        """Name property should return 'range'."""
        validator = RangeValidator(min_value=0, max_value=100)
        assert validator.name == "range"


# ============================================================================
# EqualsValidator Tests
# ============================================================================


class TestEqualsValidator:
    """Tests for EqualsValidator."""

    def test_passes_exact_match(self) -> None:
        """Exact match should pass."""
        validator = EqualsValidator(expected=100)
        outcome = validator.validate("count", 100, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_fails_no_match(self) -> None:
        """Non-matching value should fail."""
        validator = EqualsValidator(expected=100)
        outcome = validator.validate("count", 99, {})
        assert outcome.status == ValidationStatus.FAILED
        assert "does not equal" in outcome.message

    def test_tolerance_passes(self) -> None:
        """Value within tolerance should pass."""
        validator = EqualsValidator(expected=100, tolerance=0.1)
        outcome = validator.validate("count", 100.05, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_tolerance_fails(self) -> None:
        """Value outside tolerance should fail."""
        validator = EqualsValidator(expected=100, tolerance=0.1)
        outcome = validator.validate("count", 101, {})
        assert outcome.status == ValidationStatus.FAILED

    @pytest.mark.parametrize("tolerance", [-0.1, float("nan"), float("inf")])
    def test_rejects_invalid_tolerance(self, tolerance: float) -> None:
        """Tolerance must describe a finite, non-negative distance."""
        with pytest.raises(ValueError, match="finite non-negative"):
            EqualsValidator(expected=100, tolerance=tolerance)

    def test_skips_non_numeric(self) -> None:
        """Non-numeric values should be skipped."""
        validator = EqualsValidator(expected=100)
        outcome = validator.validate("value", "hundred", {})
        assert outcome.status == ValidationStatus.SKIPPED

    def test_name_property(self) -> None:
        """Name property should return 'equals'."""
        validator = EqualsValidator(expected=100)
        assert validator.name == "equals"


# ============================================================================
# ValidatorRegistry Tests
# ============================================================================


class TestValidatorRegistry:
    """Tests for ValidatorRegistry."""

    def test_register_and_create(self) -> None:
        """Should register and create validator."""
        registry = ValidatorRegistry()
        registry.register("min", MinValidator)

        validator = registry.create("min", min_value=0)
        assert isinstance(validator, MinValidator)
        assert validator.min_value == 0

    def test_list_validators(self) -> None:
        """Should list registered validators."""
        registry = ValidatorRegistry()
        registry.register("min", MinValidator)
        registry.register("max", MaxValidator)

        validators = registry.list_validators()
        assert "min" in validators
        assert "max" in validators

    def test_unregister(self) -> None:
        """Should unregister validator."""
        registry = ValidatorRegistry()
        registry.register("min", MinValidator)

        assert registry.unregister("min") is True
        assert registry.get("min") is None

    def test_unregister_nonexistent(self) -> None:
        """Unregistering nonexistent should return False."""
        registry = ValidatorRegistry()
        assert registry.unregister("nonexistent") is False

    def test_create_unknown_raises(self) -> None:
        """Creating unknown validator should raise."""
        registry = ValidatorRegistry()
        with pytest.raises(KeyError, match="Unknown validator"):
            registry.create("unknown")

    def test_clear(self) -> None:
        """Clear should remove all validators."""
        registry = ValidatorRegistry()
        registry.register("min", MinValidator)
        registry.clear()

        assert len(registry.list_validators()) == 0


# ============================================================================
# Global Registry Tests
# ============================================================================


class TestGlobalRegistry:
    """Tests for global registry functions."""

    def setup_method(self) -> None:
        """Reset registry before each test."""
        reset_validator_registry()

    def teardown_method(self) -> None:
        """Reset registry after each test."""
        reset_validator_registry()

    def test_get_default_registry(self) -> None:
        """Should return a ValidatorRegistry."""
        registry = get_default_validator_registry()
        assert isinstance(registry, ValidatorRegistry)

    def test_builtin_validators_registered(self) -> None:
        """Built-in validators should be registered by default."""
        registry = get_default_validator_registry()
        validators = registry.list_validators()

        assert "min" in validators
        assert "max" in validators
        assert "equals" in validators
        assert "range" in validators

    def test_get_validator(self) -> None:
        """get_validator should create from global registry."""
        validator = get_validator("min", min_value=0)
        assert isinstance(validator, MinValidator)

    def test_register_validator_decorator(self) -> None:
        """@register_validator should register class."""

        @register_validator("custom_test")
        class CustomValidator:
            @property
            def name(self) -> str:
                return "custom_test"

            def validate(self, metric_name, value, context):
                return ValidationOutcome.passed()

        validator = get_validator("custom_test")
        assert validator.name == "custom_test"


# ============================================================================
# Protocol Compliance Tests
# ============================================================================


class TestProtocolCompliance:
    """Tests that validators properly implement the protocol."""

    def test_min_validator_is_validator(self) -> None:
        """MinValidator should implement Validator protocol."""
        validator = MinValidator(min_value=0)
        assert isinstance(validator, Validator)

    def test_max_validator_is_validator(self) -> None:
        """MaxValidator should implement Validator protocol."""
        validator = MaxValidator(max_value=100)
        assert isinstance(validator, Validator)

    def test_range_validator_is_validator(self) -> None:
        """RangeValidator should implement Validator protocol."""
        validator = RangeValidator(min_value=0, max_value=100)
        assert isinstance(validator, Validator)

    def test_equals_validator_is_validator(self) -> None:
        """EqualsValidator should implement Validator protocol."""
        validator = EqualsValidator(expected=100)
        assert isinstance(validator, Validator)

    def test_custom_validator_is_validator(self) -> None:
        """Custom validator implementing protocol should pass isinstance check."""

        class MyValidator:
            @property
            def name(self) -> str:
                return "my"

            def validate(self, metric_name, value, context):
                return ValidationOutcome.passed()

        assert isinstance(MyValidator(), Validator)


# ============================================================================
# ThresholdRuleValidator Tests (11.8.3)
# ============================================================================


class TestThresholdRuleValidator:
    """Tests for ThresholdRuleValidator."""

    def test_from_rule_with_min(self) -> None:
        """ThresholdRuleValidator with min threshold."""
        rule = ThresholdRule(min=0.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        assert validator.name == "threshold"
        outcome = validator.validate("count", 10, {})
        assert outcome.status == ValidationStatus.PASSED

    def test_from_rule_with_max(self) -> None:
        """ThresholdRuleValidator with max threshold."""
        rule = ThresholdRule(max=100.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        outcome = validator.validate("count", 50, {})
        assert outcome.status == ValidationStatus.PASSED
        outcome_fail = validator.validate("count", 150, {})
        assert outcome_fail.status == ValidationStatus.FAILED

    def test_from_rule_with_eq(self) -> None:
        """ThresholdRuleValidator with eq threshold."""
        rule = ThresholdRule(eq=42.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        outcome = validator.validate("answer", 42.0, {})
        assert outcome.status == ValidationStatus.PASSED
        outcome_fail = validator.validate("answer", 41.0, {})
        assert outcome_fail.status == ValidationStatus.FAILED

    def test_from_rule_with_range(self) -> None:
        """ThresholdRuleValidator with min and max (range)."""
        rule = ThresholdRule(min=0.0, max=100.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        assert (
            validator.validate("percentage", 50, {}).status == ValidationStatus.PASSED
        )
        assert (
            validator.validate("percentage", -1, {}).status == ValidationStatus.FAILED
        )
        assert (
            validator.validate("percentage", 101, {}).status == ValidationStatus.FAILED
        )

    def test_skips_non_numeric(self) -> None:
        """ThresholdRuleValidator skips non-numeric values."""
        rule = ThresholdRule(min=0.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        outcome = validator.validate("count", "not a number", {})
        assert outcome.status == ValidationStatus.SKIPPED

    def test_skips_none(self) -> None:
        """ThresholdRuleValidator skips None values."""
        rule = ThresholdRule(min=0.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        outcome = validator.validate("count", None, {})
        assert outcome.status == ValidationStatus.SKIPPED

    def test_implements_validator_protocol(self) -> None:
        """ThresholdRuleValidator should implement Validator protocol."""
        rule = ThresholdRule(min=0.0)
        validator = ThresholdRuleValidator.from_rule(rule)
        assert isinstance(validator, Validator)

    def test_direct_construction(self) -> None:
        """ThresholdRuleValidator can be constructed directly."""
        validator = ThresholdRuleValidator(min_value=0, max_value=100)
        assert validator.validate("score", 50, {}).status == ValidationStatus.PASSED
        assert validator.validate("score", -1, {}).status == ValidationStatus.FAILED
        assert validator.validate("score", 101, {}).status == ValidationStatus.FAILED


# ============================================================================
# validate_results() Tests (11.8.3)
# ============================================================================


class TestValidateResults:
    """Tests for validate_results high-level function."""

    def test_global_validators(self) -> None:
        """Global validators apply to all metrics."""
        results = [
            {"metric": "count", "value": 100},
            {"metric": "count", "value": 200},
        ]
        validators = {"count": MinValidator(min_value=0)}
        outcomes = validate_results(results, validators=validators)
        # Each result yields one outcome
        assert len(outcomes) == 2
        # All should pass since values > 0
        for _result, outcome in outcomes:
            assert outcome.status == ValidationStatus.PASSED

    def test_column_validators(self) -> None:
        """Column-specific validators apply only to that column."""
        results = [
            {"metric": "null_count", "value": 5, "column": "email"},
            {"metric": "null_count", "value": 0, "column": "name"},
        ]
        column_validators = {
            "email": {"null_count": MaxValidator(max_value=10)},
            "name": {"null_count": MaxValidator(max_value=0)},
        }
        outcomes = validate_results(
            results, validators={}, column_validators=column_validators
        )
        assert len(outcomes) == 2
        # email column passes (5 <= 10)
        assert outcomes[0][1].status == ValidationStatus.PASSED
        # name column passes (0 <= 0)
        assert outcomes[1][1].status == ValidationStatus.PASSED

    def test_column_validator_overrides_global(self) -> None:
        """Column-specific validators take precedence over global validators."""
        results = [
            {"metric": "row_count", "value": 500, "column": "special"},
        ]
        # Global requires >= 1000, but column-specific requires >= 100
        global_validators = {"row_count": MinValidator(min_value=1000)}
        column_validators = {"special": {"row_count": MinValidator(min_value=100)}}
        outcomes = validate_results(
            results,
            validators=global_validators,
            column_validators=column_validators,
        )
        assert len(outcomes) == 1
        # Column validator wins, so 500 >= 100 passes
        assert outcomes[0][1].status == ValidationStatus.PASSED

    def test_empty_results(self) -> None:
        """Empty results return empty outcomes."""
        outcomes = validate_results([], validators={"count": MinValidator(min_value=0)})
        assert outcomes == []

    def test_no_validators(self) -> None:
        """Results without matching validators are skipped."""
        results = [{"metric": "count", "value": 100}]
        outcomes = validate_results(results, validators={})
        # No validator for "count", so no outcomes
        assert len(outcomes) == 0

    def test_failure_propagates(self) -> None:
        """Validation failures are captured in outcomes."""
        results = [{"metric": "count", "value": -5}]
        validators = {"count": MinValidator(min_value=0)}
        outcomes = validate_results(results, validators=validators)
        assert len(outcomes) == 1
        result, outcome = outcomes[0]
        assert outcome.status == ValidationStatus.FAILED

    def test_skips_invalid_results(self) -> None:
        """Results without metric field are skipped."""
        results = [
            {"value": 100},  # No metric field
            {"metric": None, "value": 50},  # metric is None
            {"metric": "", "value": 25},  # metric is empty string
        ]
        validators = {"count": MinValidator(min_value=0)}
        outcomes = validate_results(results, validators=validators)
        assert len(outcomes) == 0
