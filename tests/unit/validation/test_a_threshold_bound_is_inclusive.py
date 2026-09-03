"""A value exactly on a threshold must not violate it.

`CONFIG_REFERENCE.md` promises this in as many words:

    min | Minimum acceptable value (inclusive)
    max | Maximum acceptable value (inclusive)

It is the most consequential semantic in the product. The README quickstart
sets `column_null_percentage: max: 0.0`, which means "no nulls is acceptable";
under an exclusive reading a perfectly clean column would be reported as
violating.

Nothing tested it directly. Flipping `numeric_value > rule.max` to `>=`
survived all 33 tests in the threshold-focused files, and the nine failures it
caused across the whole suite were incidental -- a GX regex negation, a
migrated config, an inferred config -- none of which has the boundary as its
subject. Adjust one of those fixtures and the promise becomes untested with
nothing to say so.

The `just_inside` cases are the ones that matter: `just_outside` would still
fail under an exclusive reading, so on its own it proves nothing.
"""

from __future__ import annotations

import pytest

from heldtospec.config.models import ThresholdRule
from heldtospec.validation.thresholds import check_thresholds


def _violations(value: float, **bounds: float):
    return check_thresholds(
        [{"metric": "column_null_percentage", "column": "email", "value": value}],
        {"column_null_percentage": ThresholdRule(**bounds)},
        {},
    )


@pytest.mark.parametrize("bound", [0.0, 10.0, -2.5])
def test_a_value_exactly_on_the_maximum_is_accepted(bound: float):
    assert _violations(bound, max=bound) == []


@pytest.mark.parametrize("bound", [0.0, 10.0, -2.5])
def test_a_value_exactly_on_the_minimum_is_accepted(bound: float):
    assert _violations(bound, min=bound) == []


def test_a_value_above_the_maximum_still_violates():
    """Guard: without this the tests above pass on a checker that never fires."""
    violations = _violations(10.5, max=10.0)

    assert len(violations) == 1, violations
    assert violations[0].threshold_type == "max"


def test_a_value_below_the_minimum_still_violates():
    violations = _violations(9.5, min=10.0)

    assert len(violations) == 1, violations
    assert violations[0].threshold_type == "min"
