"""Which bound a failed validator is blamed on, and how it is described.

`validation/thresholds.py` decides the verdict, and `_violation_from_outcome`
decides how that verdict reads. `cli/errors.py` renders a violation as
`"↑ exceeds" if threshold_type == "max" else "↓ below"`, so blaming the wrong
bound prints a wrong sentence about correct data.

Mutation found the gap: 42 of 51 operator mutants died against the module's
existing tests and nine lived, four of them here. Two are the bound-selection
comparisons:

    if kind == "max" and value <= bound: continue     # line 237
    if kind == "min" and value >= bound: continue     # line 239

Widening either -- `<=` to `<`, `>=` to `>` -- changes nothing until a value
sits *exactly* on a bound while the validator fails for another reason. A
range validator cannot produce that, because a value on its bound passes. A
rule carrying `eq` alongside `min` and `max` can: 5.0 satisfies `min: 5` and
fails `eq: 7`, and the widened comparison then reports "below 5.0" for a value
of exactly 5.0.

The other two are the bool check. `isinstance(True, int)` is true in Python,
so `and not isinstance(value, bool)` is what stops `True` being treated as the
number 1 -- and nothing sent a bool.

One mutant in the module survives and is not covered here: line 354,
`outcome.message or "the validator skipped it"`, turned into `and`. It is the
default text in a `logger.warning` for a validator that neither passed nor
failed, so the mutant changes a log line and nothing else -- no return value,
no violation, no exit code. Killing it means asserting log output, which pins
wording that is meant to be edited. Recorded rather than chased.
"""

from __future__ import annotations

import pytest

from heldtospec.config.models import ThresholdRule, ValidatorConfig
from heldtospec.validation.builtin_validators import ThresholdRuleValidator
from heldtospec.validation.thresholds import (
    _coerce_numeric_value,
    _violation_from_outcome,
    apply_validators,
    check_thresholds,
    describe_violation,
)


@pytest.fixture
def rule_validator() -> ThresholdRuleValidator:
    """Bounds that a value can satisfy while still failing the rule."""
    return ThresholdRuleValidator(min_value=5.0, max_value=10.0, eq_value=7.0)


@pytest.mark.parametrize("value,bound_it_sits_on", [(5.0, "min"), (10.0, "max")])
def test_a_value_resting_on_a_bound_is_not_blamed_on_it(
    value: float, bound_it_sits_on: str, rule_validator
):
    """It failed `eq`; `min` and `max` were both satisfied exactly."""
    outcome = rule_validator.validate("m", value, {})

    violation = _violation_from_outcome("m", "c", value, rule_validator, outcome)

    assert violation.threshold_type == "eq", (
        f"a value of {value} satisfies {bound_it_sits_on} exactly and failed on "
        f"eq, and was reported as a {violation.threshold_type} violation "
        f"against {violation.threshold}"
    )
    assert violation.threshold == 7.0


@pytest.mark.parametrize("value,expected", [(3.0, "min"), (12.0, "max")])
def test_a_value_past_a_bound_is_blamed_on_that_bound(
    value: float, expected: str, rule_validator
):
    """The other side: without this the tests above pass on a function that
    always answers `eq`."""
    outcome = rule_validator.validate("m", value, {})

    violation = _violation_from_outcome("m", "c", value, rule_validator, outcome)

    assert violation.threshold_type == expected


def test_a_boolean_is_not_a_number_here(rule_validator):
    """`isinstance(True, int)` is true, so `and not isinstance(value, bool)` is
    the only thing stopping `True` from being compared against a bound as 1."""
    outcome = rule_validator.validate("m", True, {})

    violation = _violation_from_outcome("m", "c", True, rule_validator, outcome)

    assert violation.threshold_type not in ("min", "max"), (
        "a boolean was placed on one side of a numeric bound; it is not a "
        f"quantity, and was reported as {violation.threshold_type}"
    )


def test_the_description_carries_the_validator_message():
    """`f"{where}: {detail}" + (f" - {message}" if message else "")`.

    Turning that `+` into `-` is a TypeError on two strings, and it survived --
    nothing in the selection rendered a violation with a message attached.
    """
    violation = _violation_from_outcome(
        "m",
        "c",
        3.0,
        ThresholdRuleValidator(min_value=5.0),
        ThresholdRuleValidator(min_value=5.0).validate("m", 3.0, {}),
    )

    rendered = describe_violation(violation)

    assert "3.0" in rendered and "5.0" in rendered, rendered
    assert rendered.startswith("m") or "m" in rendered, rendered


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("42", 42.0),
        ("3.5", 3.5),
        # `json.loads` turns these into a bool, and `isinstance(True, int)` is
        # true. Without `and not isinstance(parsed, bool)` a metric reporting
        # the string "true" would be compared against a numeric bound as 1.
        ("true", None),
        ("false", None),
        ("not json at all", None),
    ],
)
def test_a_json_encoded_value_is_coerced_only_when_it_is_a_number(raw, expected):
    """`_coerce_numeric_value` accepts a JSON-serialised number, and must not
    accept a JSON-serialised boolean. Two mutants lived on that one clause."""
    assert _coerce_numeric_value(raw) == expected


def test_a_row_without_a_usable_metric_name_is_skipped():
    """`if not isinstance(metric_name, str) or not metric_name: continue`.

    Turned into `and`, an *empty* metric name stops being skipped: the first
    operand is false for `""` because it is a string, so the row is processed
    and matched against a threshold keyed on the empty string. A row with no
    metric name is not a measurement of anything.
    """
    rows = [{"metric": "", "column": "c", "value": 999.0}]

    violations = check_thresholds(rows, {"": ThresholdRule(max=1.0)}, {})

    assert violations == [], (
        "a row with an empty metric name produced a violation; it names no "
        f"measurement: {violations}"
    )


def test_a_column_validator_wins_over_the_global_one():
    """`built_columns.get(...).get(metric) or built.get(metric)`.

    The `or` is a fallback: use the column's validator, and the global one only
    when the column has none. Turned into `and`, a column that *has* its own
    validator gets the global one instead -- the specific setting is read, found,
    and then discarded for the general one.
    """
    rows = [{"metric": "m", "column": "c", "value": 50.0}]

    merged = apply_validators(
        rows,
        # Specs, not instances: `apply_validators` calls `create_validator()`
        # on whatever it is handed.
        {"m": ValidatorConfig(type="max", params={"max_value": 1000.0})},
        {"c": {"m": ValidatorConfig(type="max", params={"max_value": 10.0})}},
        [],
    )

    assert len(merged) == 1, (
        "the column's own validator caps this metric at 10 and the value is "
        f"50, so it must fail; the global cap of 1000 would let it pass: {merged}"
    )
    assert merged[0].threshold == 10.0, merged[0]
