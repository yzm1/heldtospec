"""This package must not drift from the core metrics it shadows.

`src/quivra/metrics/stats.py` already defines `ks_test` and
`population_stability_index`. The classes here carry the *same two* `name`
attributes and register through the `quivra.metrics` entry-point group, which
metric discovery loads after the built-ins - so installing this package
replaces core's implementations with these.

That is how a real bug came back. Core's `KSTest` was fixed to guard the series
after dropping nulls; this copy still had the pre-fix `len(data) == 0` check, so
an all-null column reached scipy and the metric returned
`MetricResult(value=nan, error=None)` - a silent success that no threshold can
fail. A user who installed this package to gain statistical metrics silently
downgraded two they already had.

These tests compare the two implementations directly rather than restating what
either should return, so any future divergence fails here instead of shipping.
They need core importable, which is how CI runs them: the `extensions` job
installs `quivra` and then this package.
"""

import math

import numpy as np
import polars as pl
import pytest

core_stats = pytest.importorskip(
    "quivra.metrics.stats", reason="core quivra is required to compare against"
)
from quivra_stats.metrics import KSTest as ExtKS  # noqa: E402
from quivra_stats.metrics import PopulationStabilityIndex as ExtPSI  # noqa: E402

PAIRS = [
    pytest.param(core_stats.KSTest, ExtKS, id="ks_test"),
    pytest.param(
        core_stats.PopulationStabilityIndex, ExtPSI, id="population_stability_index"
    ),
]


def _cases():
    rng = np.random.default_rng(0)
    return {
        "identical_numeric": pl.LazyFrame(
            {"a": rng.normal(0, 1, 500), "e": rng.normal(0, 1, 500)}
        ),
        "drifted_numeric": pl.LazyFrame(
            {"a": rng.normal(2, 1, 500), "e": rng.normal(0, 1, 500)}
        ),
        "categorical": pl.LazyFrame(
            {"a": ["A"] * 30 + ["B"] * 70, "e": ["A"] * 50 + ["B"] * 50}
        ),
        "all_null_actual": pl.LazyFrame(
            {"a": [None] * 5, "e": [1.0, 2, 3, 4, 5]},
            schema={"a": pl.Float64, "e": pl.Float64},
        ),
        "constant_column": pl.LazyFrame({"a": [1.0] * 50, "e": [1.0] * 50}),
        "single_row": pl.LazyFrame({"a": [1.0], "e": [2.0]}),
        "unseen_category": pl.LazyFrame({"a": ["X"] * 10, "e": ["A"] * 10}),
    }


def _outcome(metric_cls, frame):
    """(errored?, value) - the pair a caller can actually observe."""
    result = metric_cls()(frame, actual="a", expected="e")
    return result.error is not None, result.value


@pytest.mark.parametrize("core_cls,ext_cls", PAIRS)
@pytest.mark.parametrize("case", sorted(_cases()))
def test_this_package_agrees_with_core(core_cls, ext_cls, case):
    frame = _cases()[case]
    core_errored, core_value = _outcome(core_cls, frame)
    ext_errored, ext_value = _outcome(ext_cls, frame)

    assert core_errored == ext_errored, (
        f"{case}: core {'errored' if core_errored else 'succeeded'} but this "
        f"package {'errored' if ext_errored else 'succeeded'}"
    )
    if core_errored:
        return
    assert core_value == pytest.approx(ext_value, rel=1e-9, abs=1e-12), (
        f"{case}: core returned {core_value}, this package returned {ext_value}"
    )


@pytest.mark.parametrize("core_cls,ext_cls", PAIRS)
def test_both_shadow_the_same_registered_name(core_cls, ext_cls):
    """The shadowing is the reason parity matters; pin that it is still true."""
    assert core_cls.name == ext_cls.name


@pytest.mark.parametrize("core_cls,ext_cls", PAIRS)
@pytest.mark.parametrize("case", sorted(_cases()))
def test_neither_implementation_reports_nan_as_a_success(core_cls, ext_cls, case):
    """NaN with no error is unfailable by any threshold - neither may emit it."""
    for cls in (core_cls, ext_cls):
        result = cls()(_cases()[case], actual="a", expected="e")
        if result.error is None and isinstance(result.value, float):
            assert not math.isnan(result.value), (
                f"{cls.__module__}.{cls.__name__} returned NaN as a success on {case}"
            )
