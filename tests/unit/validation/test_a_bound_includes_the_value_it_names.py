"""`min: 0.95` passes at exactly 0.95, and both implementations must agree.

These are the comparisons every `min:`, `max:` and `eq:` in every config comes
down to, and each of them was free. Mutation could widen
`numeric_value < self.min_value` to `<=` and no test failed -- which is to say
nothing in the suite recorded whether a bound *includes* the value it names.

That is the single most consequential boundary in the tool. `min: 0.95` on a
completeness metric is written by someone who means "0.95 is acceptable", and
a metric sitting exactly on its bound is not a rare case: thresholds get set
to the number the data already produces.

**Two implementations, one meaning.** `check_thresholds` evaluates rules on the
main path; `ThresholdRuleValidator` evaluates the same rules through the
pluggable-validator protocol. They are separate code, and a config does not
say which one will read it. So the boundary is asserted once per implementation
*and* the two are cross-checked against each other over a grid -- a
disagreement between them is a bug whichever side is right, and no single-sided
test can see it.

Beside the verdicts is the text that carries them. `expected` is what a report
prints next to a failure, and the shape it takes depends on which bounds were
configured: `[1.0, 2.0]`, `>= 1.0`, `<= 2.0`. All three branches survived
mutation, so a range with only a maximum could have been reported as though it
had only a minimum, which inverts what the reader is told to fix.
"""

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
from heldtospec.validation.thresholds import check_thresholds


def _by_validator(rule: ThresholdRule, value: float) -> bool:
    """Whether the pluggable validator accepts the value."""
    outcome = ThresholdRuleValidator.from_rule(rule).validate("m", value, {})
    return outcome.status.value == "passed"


def _by_check_thresholds(rule: ThresholdRule, value: float) -> bool:
    """Whether the main path accepts it."""
    rows = [{"metric": "m", "column": None, "value": value}]
    return not check_thresholds(rows, {"m": rule}, {})


class TestABoundIsInclusive:
    """Exactly at the bound is acceptable, on both paths."""

    @pytest.mark.parametrize(
        "accepts", [_by_validator, _by_check_thresholds], ids=["validator", "main"]
    )
    def test_a_minimum_admits_its_own_value(self, accepts):
        rule = ThresholdRule(min=0.95)

        assert accepts(rule, 0.95) is True
        assert accepts(rule, 0.96) is True
        assert accepts(rule, 0.94) is False

    @pytest.mark.parametrize(
        "accepts", [_by_validator, _by_check_thresholds], ids=["validator", "main"]
    )
    def test_a_maximum_admits_its_own_value(self, accepts):
        rule = ThresholdRule(max=5)

        assert accepts(rule, 5) is True
        assert accepts(rule, 4) is True
        assert accepts(rule, 6) is False

    @pytest.mark.parametrize(
        "accepts", [_by_validator, _by_check_thresholds], ids=["validator", "main"]
    )
    def test_an_equality_admits_only_its_own_value(self, accepts):
        rule = ThresholdRule(eq=5.0)

        assert accepts(rule, 5.0) is True
        assert accepts(rule, 4.9) is False
        assert accepts(rule, 5.1) is False

    def test_the_standalone_min_and_max_validators_agree(self):
        """`MinValidator` and `MaxValidator` are a third way to express the
        same bound, reachable from a config's `validators:` block."""
        assert MinValidator(min_value=0.95).validate("m", 0.95, {}).status.value == (
            "passed"
        )
        assert MinValidator(min_value=0.95).validate("m", 0.94, {}).status.value == (
            "failed"
        )
        assert MaxValidator(max_value=5).validate("m", 5, {}).status.value == "passed"
        assert MaxValidator(max_value=5).validate("m", 6, {}).status.value == "failed"


class TestTheTwoImplementationsAgree:
    """Cross-check: a config does not choose which of them reads it.

    Each is an independent oracle for the other. A grid rather than a handful
    of cases, because the failure this guards against is one of them being
    edited without the other -- and that shows up as a single cell.
    """

    RULES = [
        ThresholdRule(min=0.95),
        ThresholdRule(max=5),
        ThresholdRule(eq=5.0),
        ThresholdRule(min=1.0, max=5.0),
        ThresholdRule(min=1.0, max=1.0),
    ]

    VALUES = [0.0, 0.94, 0.95, 0.96, 1.0, 4.9, 5.0, 5.1, 6.0, -1.0]

    @pytest.mark.parametrize("rule", RULES, ids=lambda r: str(r))
    def test_every_value_gets_the_same_verdict_from_both(self, rule):
        disagreements = [
            (value, _by_validator(rule, value), _by_check_thresholds(rule, value))
            for value in self.VALUES
            if _by_validator(rule, value) != _by_check_thresholds(rule, value)
        ]

        assert not disagreements, (
            f"{rule} was read differently by the two implementations: {disagreements}"
        )

    def test_the_grid_actually_exercises_both_verdicts(self):
        """Non-vacuity: a grid where everything passes, or everything fails,
        would agree trivially."""
        verdicts = {
            _by_validator(rule, value) for rule in self.RULES for value in self.VALUES
        }

        assert verdicts == {True, False}


class TestARangeOfExactlyOneValue:
    """`min` and `max` set to the same number is a legitimate rule.

    It says "must be exactly this", which is what a caller writing
    `range: {min: 1.0, max: 1.0}` means. The constructor refuses a range that
    no value can satisfy, and moving that comparison by one turns this from
    the strictest possible range into a configuration error.
    """

    def test_it_is_accepted_and_admits_its_value(self):
        validator = RangeValidator(min_value=1.0, max_value=1.0)

        assert validator.validate("m", 1.0, {}).status.value == "passed"

    def test_and_refuses_anything_else(self):
        validator = RangeValidator(min_value=1.0, max_value=1.0)

        assert validator.validate("m", 1.0001, {}).status.value == "failed"
        assert validator.validate("m", 0.9999, {}).status.value == "failed"

    def test_a_range_no_value_can_satisfy_is_refused_at_construction(self):
        """Non-vacuity for the row above: the check is still there."""
        with pytest.raises(ValueError, match="greater than max_value"):
            RangeValidator(min_value=2.0, max_value=1.0)

    def test_a_range_with_neither_bound_is_refused_too(self):
        with pytest.raises(ValueError, match="At least one of"):
            RangeValidator()


class TestWhatTheFailureSaysWasExpected:
    """`expected` is the line a report prints beside the value."""

    def test_a_two_sided_range_is_written_as_an_interval(self):
        outcome = RangeValidator(min_value=1.0, max_value=2.0).validate("m", 5.0, {})

        assert outcome.expected == "[1.0, 2.0]"

    def test_a_floor_alone_is_written_as_a_floor(self):
        outcome = RangeValidator(min_value=1.0).validate("m", 0.0, {})

        assert outcome.expected == ">= 1.0"

    def test_a_ceiling_alone_is_written_as_a_ceiling(self):
        """The branch that would otherwise be reported as a floor, telling the
        reader to raise a value that is already too high."""
        outcome = RangeValidator(max_value=2.0).validate("m", 5.0, {})

        assert outcome.expected == "<= 2.0"

    def test_the_three_shapes_are_all_different(self):
        """Stated as a set, so two branches collapsing into one fails here
        even if each row above still happens to match."""
        shapes = {
            RangeValidator(min_value=1.0, max_value=2.0)
            .validate("m", 9.0, {})
            .expected,
            RangeValidator(min_value=1.0).validate("m", 0.0, {}).expected,
            RangeValidator(max_value=2.0).validate("m", 9.0, {}).expected,
        }

        assert len(shapes) == 3, shapes

    def test_an_exact_match_is_written_without_a_tolerance(self):
        """A tolerance of zero is not a tolerance, and printing `5.0 ± 0`
        invites the reader to look for a slack that does not exist."""
        outcome = EqualsValidator(expected=5.0).validate("m", 6.0, {})

        assert outcome.expected == "5.0"

    def test_a_real_tolerance_is_written_out(self):
        outcome = EqualsValidator(expected=5.0, tolerance=0.5).validate("m", 6.0, {})

        assert outcome.expected == "5.0 ± 0.5"

    def test_a_value_inside_the_tolerance_passes(self):
        """Non-vacuity: the tolerance has to do something."""
        assert (
            EqualsValidator(expected=5.0, tolerance=0.5)
            .validate("m", 5.4, {})
            .status.value
            == "passed"
        )

    def test_the_tolerance_boundary_is_inclusive_like_the_others(self):
        assert (
            EqualsValidator(expected=5.0, tolerance=0.5)
            .validate("m", 5.5, {})
            .status.value
            == "passed"
        )


class TestWhichBoundIsReportedFirst:
    """`eq` is checked before `min` and `max`, and only one failure is
    reported. Which one reaches the user decides what they go and fix."""

    def test_an_equality_breach_is_reported_as_an_equality(self):
        rule = ThresholdRule(eq=5.0)
        outcome = ThresholdRuleValidator.from_rule(rule).validate("m", 9.0, {})

        assert outcome.expected == "== 5.0"

    def test_a_value_below_a_two_sided_rule_names_the_minimum(self):
        rule = ThresholdRule(min=1.0, max=5.0)
        outcome = ThresholdRuleValidator.from_rule(rule).validate("m", 0.0, {})

        assert outcome.expected == ">= 1.0"

    def test_a_value_above_it_names_the_maximum(self):
        rule = ThresholdRule(min=1.0, max=5.0)
        outcome = ThresholdRuleValidator.from_rule(rule).validate("m", 9.0, {})

        assert outcome.expected == "<= 5.0"


class TestAValueThatIsNotANumber:
    """Skipped, not failed: an unmeasurable value is not a breach."""

    @pytest.mark.parametrize(
        "validator",
        [
            MinValidator(min_value=1.0),
            MaxValidator(max_value=1.0),
            RangeValidator(min_value=1.0, max_value=2.0),
            EqualsValidator(expected=1.0),
            ThresholdRuleValidator(min_value=1.0),
        ],
        ids=lambda v: type(v).__name__,
    )
    def test_it_is_skipped_rather_than_failed(self, validator):
        outcome = validator.validate("m", {"not": "a number"}, {})

        assert outcome.status.value == "skipped"
        assert "non-numeric" in outcome.message
