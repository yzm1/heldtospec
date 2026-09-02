"""A validator that reached a verdict must not have it discarded.

`apply_validators` dropped any failing outcome whose metric value would not
coerce to a float:

    numeric_value = _coerce_numeric_value(row.get("value"))
    if numeric_value is None:
        logger.warning(...)   # and the failure is gone
        continue

A *skip* is handled earlier and a *pass* returns early, so everything reaching
that branch is a validator that already decided the data was bad. Dropping it
meant a custom validator failing on a string metric result - a schema-drift
payload, a JSON blob, an "ERROR: ..." string - produced no violation and the run
exited 0. The only trace was a WARNING, in the log of a green build.

The reason a number was demanded is that `ThresholdViolation.value` was typed
`float`. It now admits the raw value; every consumer formats it with `str()` or
an f-string rather than doing arithmetic on it.

This is the family of findings 399, 434 and 435 - a gate that cannot be
evaluated silently passing - but a step worse: here the gate *was* evaluated and
its answer was thrown away.
"""

import pytest

from heldtospec.config.models import ValidatorConfig
from heldtospec.validation.thresholds import ThresholdViolation, apply_validators
from heldtospec.validation.validators import (
    ValidationOutcome,
    get_default_validator_registry,
    register_validator,
)

DRIFT = "drift: column `amount` removed"


@pytest.fixture(autouse=True)
def drift_validator():
    """A plausible custom validator over a non-numeric metric result."""

    @register_validator("drift_detected")
    class DriftValidator:
        name = "drift_detected"

        def __init__(self, **params):
            self.params = params

        def validate(self, metric_name, value, context):
            if isinstance(value, str) and "drift" in value:
                return ValidationOutcome.failed(f"schema drift detected: {value}")
            return ValidationOutcome.passed()

    yield
    get_default_validator_registry().unregister("drift_detected")


def _apply(value):
    return apply_validators(
        [{"metric": "schema_drift", "column": "amount", "value": value}],
        {"schema_drift": ValidatorConfig(type="drift_detected", params={})},
        None,
        [],
    )


def test_a_failure_on_a_string_value_is_reported():
    violations = _apply(DRIFT)
    assert violations, "the validator failed but no violation was reported"
    assert violations[0].metric == "schema_drift"
    assert violations[0].column == "amount"


def test_the_violation_carries_the_value_and_the_reason():
    """Reporting the failure is only useful if it says what failed and why."""
    violation = _apply(DRIFT)[0]
    assert violation.value == DRIFT
    assert "schema drift detected" in (violation.message or "")


def test_a_passing_validator_still_reports_nothing():
    """The converse: widening the type must not turn passes into violations."""
    assert _apply("all columns present") == []


def test_numeric_failures_are_unchanged():
    """The ordinary path keeps its numeric bound and comparison."""

    @register_validator("always_fail_numeric")
    class AlwaysFail:
        name = "always_fail_numeric"
        max_value = 10.0

        def __init__(self, **params):
            pass

        def validate(self, metric_name, value, context):
            return ValidationOutcome.failed("too big")

    try:
        violations = apply_validators(
            [{"metric": "m", "column": "c", "value": 42.0}],
            {"m": ValidatorConfig(type="always_fail_numeric", params={})},
            None,
            [],
        )
        assert len(violations) == 1
        assert violations[0].value == 42.0
        assert violations[0].threshold_type == "max"
        assert violations[0].threshold == 10.0
    finally:
        get_default_validator_registry().unregister("always_fail_numeric")


def test_the_violation_survives_serialization():
    """A violation nothing can render is not much better than a dropped one."""
    from heldtospec.results import ExecutionStatus, TaskResult

    violation = _apply(DRIFT)[0]
    assert isinstance(violation, ThresholdViolation)
    rendered = TaskResult(
        task_name="t", status=ExecutionStatus.FAILURE, violations=[violation]
    )._repr_html_()
    assert "schema_drift" in rendered
