"""Adding a constant to every value must not change a measure of spread.

`docs/ROADMAP.md` listed large offsets among six areas covered by
"registry-driven property sweeps". Row order had none and now has one; this
is the last of the six, and it had none either.

The property is mathematical, not incidental. Standard deviation, skewness
and kurtosis are defined on deviations from the mean, so shifting every value
by the same amount cannot move them. An implementation that computes variance
as `E[x^2] - E[x]^2` loses that: at 1e12 the two terms agree to more digits
than a float64 carries, and the difference is noise. Polars is numerically
stable here today; this is the guard for the day someone reimplements one of
these in Python for a "small" case.

Subjects are named rather than derived, because deriving them would mean
"metrics that currently pass", which asserts nothing. Each is here because
shift-invariance follows from its definition, and the groups say which
definition.

`numeric_precision` is deliberately absent. It counts values with at most N
decimal places, which is a property of representation rather than of spread:
at 1e15 it moves from 100.0 to 80.0, and that is float64 behaving exactly as
specified, not a defect.
"""

import math

import polars as pl
import pytest

from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

#: Defined on deviations from the mean. This is the group where a naive
#: implementation loses precision, and the reason the sweep exists.
SPREAD_METRICS = (
    "column_stddev",
    "column_skewness",
    "column_kurtosis",
    "zero_variance_check",
    "outlier_count",
)

#: Defined on the shape of the data rather than its magnitude: counting rows,
#: nulls, duplicates or distinct values cannot depend on where the values sit
#: on the number line.
STRUCTURAL_METRICS = (
    "row_count",
    "column_null_percentage",
    "column_uniqueness_percentage",
    "column_cardinality",
    "column_entropy",
    "duplicate_row_count",
    "type_mismatch_check",
)

#: Where the invariance is exact. Measured, not assumed: up to 1e9 every
#: metric below returns bit-identical values under a shift. Beyond it they
#: degrade at very different rates, which the boundary test at the end pins.
OFFSETS = (1e3, 1e6, 1e9)

VALUES = [1.0, 2.0, 3.0, 4.0, 5.0, 9.0, 2.5]


@pytest.fixture(scope="module", autouse=True)
def _registry():
    discover_and_load_all_metrics()


def test_every_named_metric_exists():
    """Guard: a renamed metric would silently drop out of the sweep."""
    discover_and_load_all_metrics()
    missing = [
        name for name in (*SPREAD_METRICS, *STRUCTURAL_METRICS) if name not in _REGISTRY
    ]
    assert not missing, f"named in this sweep but not registered: {missing}"


def _value(name: str, values: list[float]):
    result = _REGISTRY[name].callable(pl.LazyFrame({"col": values}))
    assert result.error is None, f"'{name}' errored on {values[:3]}...: {result.error}"
    return result.value


@pytest.mark.parametrize("offset", OFFSETS)
@pytest.mark.parametrize("name", SPREAD_METRICS)
def test_a_spread_metric_is_unmoved_by_a_constant_offset(name, offset):
    baseline = _value(name, VALUES)
    shifted = _value(name, [value + offset for value in VALUES])

    assert math.isclose(float(baseline), float(shifted), rel_tol=1e-9, abs_tol=1e-12), (
        f"'{name}' moved from {baseline!r} to {shifted!r} when every value was "
        f"shifted by {offset:g}. Spread is defined on deviations from the mean, "
        "so it cannot depend on where those values sit."
    )


@pytest.mark.parametrize("offset", OFFSETS)
@pytest.mark.parametrize("name", STRUCTURAL_METRICS)
def test_a_structural_metric_is_unmoved_by_a_constant_offset(name, offset):
    baseline = _value(name, VALUES)
    shifted = _value(name, [value + offset for value in VALUES])

    assert baseline == shifted, (
        f"'{name}' moved from {baseline!r} to {shifted!r} under a {offset:g} "
        "shift. It counts rows or distinct values, which a constant offset "
        "cannot change."
    )


def test_a_location_metric_does_move(  # noqa: D401 - the negative control
):
    """The control. Without it, a metric returning a constant would pass above.

    If `column_mean` ever stopped tracking the offset, the sweep would be
    measuring nothing and every assertion in this file would still hold.
    """
    baseline = _value("column_mean", VALUES)
    shifted = _value("column_mean", [value + 1e9 for value in VALUES])

    assert not math.isclose(float(baseline), float(shifted)), (
        "column_mean did not move under a 1e9 shift, so this file's "
        "invariance assertions prove nothing"
    )


# --- Where the invariance stops holding ------------------------------------
#
# Measured on the values above. The point is not that these numbers are
# tolerable -- kurtosis at 1e15 is wrong by a quarter of its own value -- but
# that the boundary is known and pinned, so a change that moves it fails here
# rather than being discovered by someone profiling nanosecond timestamps.
#
#     offset     stddev     skewness   kurtosis
#     1e9        exact      exact      exact
#     1e12       2.3e-10    5.8e-05    3.8e-04
#     1e15       1.1e-04    3.9e-02    2.6e-01
#
# The ordering is the mathematics: skewness and kurtosis are third and fourth
# standardised moments, so they amplify the cancellation that stddev only
# begins to feel.

DEGRADATION = {
    (1e12, "column_stddev"): 1e-9,
    (1e12, "column_skewness"): 1e-4,
    (1e12, "column_kurtosis"): 1e-3,
    (1e15, "column_stddev"): 1e-3,
    (1e15, "column_skewness"): 1e-1,
    (1e15, "column_kurtosis"): 5e-1,
}


@pytest.mark.parametrize(("offset", "name"), sorted(DEGRADATION, key=repr))
def test_the_precision_boundary_has_not_moved(offset, name):
    """An upper bound on the error, so a regression widening it is caught.

    Deliberately not an equality: these are measurements of a floating-point
    implementation, and pinning them exactly would fail on a Polars upgrade
    that improved matters. The bound catches the direction that matters.
    """
    baseline = float(_value(name, VALUES))
    shifted = float(_value(name, [value + offset for value in VALUES]))
    drift = abs(shifted - baseline) / abs(baseline)

    assert drift <= DEGRADATION[(offset, name)], (
        f"'{name}' now drifts {drift:.2e} under a {offset:g} shift, past the "
        f"{DEGRADATION[(offset, name)]:.0e} recorded here. Precision on "
        "large-magnitude data has got worse."
    )
