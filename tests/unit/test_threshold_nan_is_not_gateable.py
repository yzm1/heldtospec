"""NaN must not silently satisfy a threshold.

`check_thresholds` already refuses to evaluate a rule against a non-numeric
value, and warns that the gate did not run - the comment there says why
silence is the real defect: "the user wrote a gate, and nothing said it did
not run." NaN slipped past that guard because NaN *is* a float.

The consequence is worse than a skipped rule. Every comparison against NaN is
False, so both `nan < rule.min` and `nan > rule.max` report "no violation" and
the run exits 0 with no output at all. The metric that produced one in practice
was `ks_test` from `packages/heldtospec-stats`, where scipy returns NaN on an empty
sample - but the guard belongs here, because the threshold layer should not
depend on every present and future metric avoiding NaN.

Infinity is deliberately still gateable: `inf > 0.1` is True, so it is a real
result rather than an absent one.
"""

import logging

import pytest

from heldtospec.config import ThresholdRule
from heldtospec.validation.thresholds import check_thresholds

NAN = float("nan")
INF = float("inf")


def _rows(value):
    return [{"metric": "drift", "column": "c", "value": value}]


@pytest.mark.parametrize(
    "rule",
    [ThresholdRule(max=0.1), ThresholdRule(min=0.9), ThresholdRule(eq=1.0)],
    ids=["max", "min", "eq"],
)
def test_nan_never_counts_as_a_satisfied_bound(rule, caplog):
    """No violation is raised - matching the documented `None` behaviour - but
    it must not happen silently."""
    with caplog.at_level(logging.WARNING, logger="heldtospec"):
        violations = check_thresholds(_rows(NAN), {"drift": rule}, {})

    assert violations == []
    assert any("was not evaluated" in record.message for record in caplog.records), (
        "a rule was skipped with no warning - the silent-pass this test exists for"
    )


def test_the_warning_names_the_metric_and_the_rule(caplog):
    with caplog.at_level(logging.WARNING, logger="heldtospec"):
        check_thresholds(_rows(NAN), {"drift": ThresholdRule(max=0.1)}, {})
    warning = " ".join(record.message for record in caplog.records)
    assert "drift" in warning and "max=0.1" in warning


@pytest.mark.parametrize("value", [NAN, "nan", "NaN"])
def test_nan_is_rejected_however_it_is_spelled(value, caplog):
    """`_coerce_numeric_value` parses strings too, and `float("nan")` succeeds,
    so the string forms have to be caught on the same path."""
    with caplog.at_level(logging.WARNING, logger="heldtospec"):
        assert (
            check_thresholds(_rows(value), {"drift": ThresholdRule(max=0.1)}, {}) == []
        )


def test_infinity_still_gates():
    """Guard against over-fixing: inf is comparable and must stay comparable."""
    assert len(check_thresholds(_rows(INF), {"drift": ThresholdRule(max=0.1)}, {})) == 1
    assert (
        len(check_thresholds(_rows(-INF), {"drift": ThresholdRule(min=0.9)}, {})) == 1
    )


def test_ordinary_values_are_unaffected():
    assert check_thresholds(_rows(0.05), {"drift": ThresholdRule(max=0.1)}, {}) == []
    assert len(check_thresholds(_rows(0.5), {"drift": ThresholdRule(max=0.1)}, {})) == 1
    # the boolean path documented in the module must keep working
    assert len(check_thresholds(_rows(True), {"drift": ThresholdRule(max=0)}, {})) == 1
