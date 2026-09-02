"""The profiling warnings fire *above* their thresholds, not at them.

PROFILING.md says "more than 5% or more than 50% nulls" and "more than 50%
zero values". The existing tests use 33%, 75%, 90% and 100% -- comfortably
inside each band, and blind to which side of the line the boundary sits on.

Measured: changing all three comparisons in `insights.py` from `>` to `>=`
leaves every one of the 45 profile tests green. A column exactly on a
threshold would start warning, the documentation would quietly be wrong, and
nothing would say so.

The exact-boundary cases are the whole point of this file, so the fractions
are chosen to land on the thresholds precisely: 1 of 20 is 5.0%, 5 of 10 is
50.0%.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.profile.core import profile_table


def _warnings(values: list, kind: str) -> list[str]:
    column = profile_table(pl.DataFrame({"v": values}), name="t").columns["v"]
    return [w for w in column.warnings if kind in w.lower()]


def test_the_fractions_land_exactly_on_the_thresholds():
    """Guard: if these stop being exact, every boundary case below is testing
    something adjacent to the boundary instead of the boundary."""
    at_five = profile_table(pl.DataFrame({"v": [1.0] * 19 + [None]}), name="t")
    at_fifty = profile_table(pl.DataFrame({"v": [1.0] * 5 + [None] * 5}), name="t")
    assert at_five.columns["v"].null_pct == 5.0
    assert at_fifty.columns["v"].null_pct == 50.0


def test_exactly_five_percent_nulls_does_not_warn():
    assert _warnings([1.0] * 19 + [None], "null") == []


def test_just_over_five_percent_nulls_warns_moderate():
    """2 of 20 is 10%, the smallest step above the threshold this fixture can
    take."""
    found = _warnings([1.0] * 18 + [None, None], "null")
    assert any("Moderate" in w for w in found), found


def test_exactly_fifty_percent_nulls_is_moderate_not_high():
    """Above 5 and not above 50, so it belongs in the lower band."""
    found = _warnings([1.0] * 5 + [None] * 5, "null")
    assert any("Moderate" in w for w in found), found
    assert not any("High" in w for w in found), found


def test_just_over_fifty_percent_nulls_is_high():
    found = _warnings([1.0] * 5 + [None] * 6, "null")
    assert any("High" in w for w in found), found


def test_exactly_fifty_percent_zeros_does_not_warn():
    assert _warnings([0.0] * 5 + [1.0, 2.0, 3.0, 4.0, 5.0], "zero") == []


def test_just_over_fifty_percent_zeros_warns():
    found = _warnings([0.0] * 6 + [1.0, 2.0, 3.0, 4.0, 5.0], "zero")
    assert any("High zero" in w for w in found), found


@pytest.mark.parametrize(
    ("label", "values"),
    [
        ("no nulls", [1.0, 2.0, 3.0]),
        ("no zeros", [1.0, 2.0, 3.0]),
    ],
)
def test_a_clean_column_warns_about_neither(label, values):
    assert _warnings(values, "null") == []
    assert _warnings(values, "zero") == []
