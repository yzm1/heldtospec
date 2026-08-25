"""This package must not overwrite metrics that core already registers.

`quivra.metrics.correlation.pearson_r` registers under `pearson_r`. This
package declared a class with the same `name` and registered it through the
`quivra.metrics` entry-point group, which discovery loads *after* the built-ins
- so `register` let this copy win and installing `quivra-ml` downgraded a metric
the user already had:

    core : value=1.0   details = correlations, strongest_predictor, strongest_r, target
    old  : value=None  details = a, b

`value=None` means the threshold layer has nothing to compare, so every
`min:`/`max:` rule written against `pearson_r` silently stopped being evaluated,
and consumers reading the documented `details['correlations']` key raised
`KeyError`.

`PearsonR` keeps its own behaviour - this package's tests exercise it directly
and document it - but it no longer *registers*, so it can no longer displace
core's. These tests pin both halves: the registered metric stays core's, and
the class remains what this package's own tests say it is.
"""

import pathlib

import polars as pl
import pytest

from quivra.metric_loader import discover_and_load_all_metrics
from quivra.metrics.correlation import pearson_r as core_pearson_r
from quivra.registry import _REGISTRY

import quivra_ml  # noqa: F401  - importing is what used to overwrite the entry
from quivra_ml import LinRegR2, PearsonR

X = pl.LazyFrame({"a": [1.0, 2, 3, 4, 5], "b": [5.0, 4, 3, 2, 1]})
Y = pl.Series("y", [1.0, 2, 3, 4, 5])


def test_importing_this_package_leaves_core_pearson_r_registered():
    discover_and_load_all_metrics()
    registered = _REGISTRY["pearson_r"].callable
    assert registered.__module__ == "quivra.metrics.correlation", (
        f"pearson_r is registered from {registered.__module__}; this package "
        "is shadowing core again"
    )


def test_the_registered_metric_still_produces_a_gateable_value():
    """The concrete cost of the old shadowing: `value` became None, so no
    threshold could be evaluated at all."""
    discover_and_load_all_metrics()
    result = _REGISTRY["pearson_r"].callable(X, Y, min_abs_correlation=0.5)
    assert result.value is not None
    assert "correlations" in result.details


def test_the_class_keeps_its_own_documented_behaviour():
    """The fix removed the registration, not the class. Its own contract - a
    flat `details` map and no `value` - is what this package's other tests
    assert, and changing it here would break them."""
    result = PearsonR()(X, Y)
    assert result.value is None
    assert set(result.details) == {"a", "b"}


def test_the_class_and_core_are_genuinely_different_implementations():
    """Pins *why* the registration had to go: these two disagree, so whichever
    registered last decided what `pearson_r` meant."""
    mine = PearsonR()(X, Y)
    theirs = core_pearson_r(X, Y)
    assert mine.value != theirs.value
    assert set(mine.details) != set(theirs.details)


def test_pearson_r_module_does_not_import_register():
    """A `@register` added back here would silently reintroduce the shadowing,
    and the registry assertion above only catches it if discovery order stays
    as it is today. This catches the cause rather than the symptom."""
    source = (
        pathlib.Path(quivra_ml.__file__).parent / "pearson_r.py"
    ).read_text(encoding="utf-8")
    assert "@register" not in source


def test_linreg_r2_is_this_packages_own_metric_and_still_registers():
    """`linreg_r2` does not exist in core, so it must keep registering - the
    fix above must not have thrown out what the package legitimately adds."""
    discover_and_load_all_metrics()
    assert "linreg_r2" in _REGISTRY
    assert _REGISTRY["linreg_r2"].callable.__module__ == "quivra_ml.linreg_r2"


class TestLinRegR2Nulls:
    """Nulls used to reach sklearn and surface as its 500-character message."""

    def test_nulls_in_predictors_are_dropped_not_forwarded_to_sklearn(self):
        result = LinRegR2()(pl.LazyFrame({"a": [1.0, None, 3, 4]}), pl.Series("y", [2.0, 4, 6, 8]))
        assert result.error is None
        assert result.value == pytest.approx(1.0)

    def test_nulls_in_the_target_are_dropped_too(self):
        result = LinRegR2()(pl.LazyFrame({"a": [1.0, 2, 3, 4]}), pl.Series("y", [2.0, None, 6, 8]))
        assert result.error is None
        assert result.value == pytest.approx(1.0)

    def test_rows_stay_aligned_when_nulls_are_dropped(self):
        """Dropping X and y separately would shift the pairing and silently
        change the answer; a perfect line must stay a perfect line."""
        result = LinRegR2()(
            pl.LazyFrame({"a": [1.0, None, 3.0, 4.0]}),
            pl.Series("y", [2.0, 99.0, 6.0, 8.0]),
        )
        assert result.value == pytest.approx(1.0)

    def test_all_null_reports_a_readable_error_not_an_sklearn_essay(self):
        result = LinRegR2()(
            pl.LazyFrame({"a": [None, None, None]}, schema={"a": pl.Float64}),
            pl.Series("y", [1.0, 2, 3]),
        )
        assert result.value is None
        assert "Insufficient data" in result.error
        assert "imputer" not in result.error.lower()
        assert len(result.error) < 200

    def test_shape_mismatch_is_still_caught(self):
        result = LinRegR2()(pl.LazyFrame({"a": [1.0, 2]}), pl.Series("y", [1.0, 2, 3]))
        assert result.value is None and "Shape mismatch" in result.error
