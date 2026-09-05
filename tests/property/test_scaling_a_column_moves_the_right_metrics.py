"""Multiplying every value by k must move location, not shape.

This is the metamorphic relation for the largest failure class here: a number
computed wrongly and reported confidently. The existing sweeps vary row order,
add a constant, and introduce nulls. None changes the *scale*, and scale is
what separates a metric that aggregates correctly from one that does not -- a
sum that averages, a stddev that forgets to take the root, a percentile reading
the wrong index. Each of those returns a plausible number for the original
column and the wrong one for a scaled copy.

Every metric's class is **predicted from what the metric means**, never
measured. Measuring it would assert whatever the code currently does, which is
the opposite of a test. `column_mean` is location because a mean has the units
of its column; `column_skewness` is dimensionless because it is a ratio of
moments; `column_cardinality` is dimensionless because multiplying by a nonzero
k is injective and cannot merge two distinct values.

The classification must be exhaustive. `test_every_candidate_is_classified`
fails when a metric is registered and not triaged, so the lists cannot quietly
fall behind the registry -- which is the mode that left the row-order sweep
"quietly dropping `column_kurtosis`".
"""

from __future__ import annotations

import math

import polars as pl
import pytest

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

#: Chosen so every scaled value is exact in binary: 1..5 times 3 is 3..15.
VALUES = [1.0, 2.0, 3.0, 4.0, 5.0]
K = 3.0

#: Carries the units of the column, so it scales with it.
LOCATION = {"column_mean", "column_median", "column_min", "column_max", "column_sum"}

#: Carries the units of the column once. Variance would be k squared; there is
#: no variance metric registered, and if one is added it belongs in its own set
#: rather than here.
SPREAD = {"column_stddev"}

#: Unit-free: a count, a proportion, a ratio of moments, or an order property.
#: A nonzero k is injective and monotonic, so distinctness, duplication and
#: ascending order all survive it unchanged.
DIMENSIONLESS = {
    "column_null_percentage",
    "column_uniqueness_percentage",
    "column_cardinality",
    "column_entropy",
    "column_skewness",
    "column_kurtosis",
    "row_count",
    "row_count_range",
    "duplicate_row_count",
    "zero_variance_check",
    "monotonic_check",
    "outlier_count",
    "value_anomaly_zscore",
    "data_exists_in_slice",
    "type_mismatch_check",
    "volume_anomaly",
}

#: Excluded with a reason, so the exclusion is auditable rather than silent.
UNCLASSIFIED = {
    "numeric_precision": "counts decimal places, which scaling changes by design",
    "sequence_gaps": "measures the size of gaps, which scales with the column",
    "cross_run_output_stability": "reads stored history, not just this frame",
    "business_hours_check": "temporal; returns None for a float column",
    "future_date_check": "temporal; returns None for a float column",
    "duplicate_timestamps": "temporal; returns None for a float column",
    "email_format": "string; returns None for a float column",
    "url_format": "string; returns None for a float column",
    "uuid_format": "string; returns None for a float column",
    "json_parseable": "string; returns None for a float column",
    "phone_format": "string; returns None for a float column",
    "encoding_check": "string; returns None for a float column",
    "leading_trailing_whitespace": "string; returns None for a float column",
}


def _is_core(meta) -> bool:
    """Whether this metric ships in the core distribution.

    The classification below is exhaustive against the registry, and the
    registry grows when an optional package is installed: `heldtospec-llm` and
    `heldtospec-ml` register through the `heldtospec.metrics` entry point
    group. That made the sweep depend on the environment -- exhaustive against
    83 metrics on a plain install and 86 with the extensions, so the same
    commit passed CI and failed for a contributor who had followed
    GETTING_STARTED and installed them from source. Which is how it was found.

    Neither list can be right in both places: naming an extension metric fails
    the mirror test wherever that package is absent, and omitting it fails the
    exhaustiveness test wherever it is present. So the sweep is scoped to the
    metrics that are always there. The extensions carry their own suites under
    `packages/*/tests`, and their metrics are a poor fit for this relation in
    any case -- `linreg_r2` takes a predictor and a target, and an LLM judge's
    score is not a deterministic function of the column at all.
    """
    target = meta.callable
    module = getattr(target, "__module__", None) or type(target).__module__
    return module.split(".", 1)[0] == "heldtospec"


def _candidates() -> set[str]:
    discover_and_load_all_metrics()
    frame = pl.LazyFrame({"col": VALUES})
    found = set()
    for name, meta in _REGISTRY.items():
        if not _is_core(meta):
            continue
        if any(spec.get("required") for spec in (meta.parameters or {}).values()):
            continue
        if meta.input_mode is MetricInputMode.PREDICTOR_TARGET:
            continue
        try:
            outcome = meta.callable(frame)
        except Exception:
            continue
        if outcome.error is None:
            found.add(name)
    return found


CANDIDATES = _candidates()


def _measure(name: str, values: list[float]):
    return _REGISTRY[name].callable(pl.LazyFrame({"col": values})).value


def _close(actual, expected) -> bool:
    if actual is None or expected is None:
        return actual is expected
    if isinstance(actual, float) and isinstance(expected, float):
        if math.isnan(actual) and math.isnan(expected):
            return True
        return math.isclose(actual, expected, rel_tol=1e-12, abs_tol=1e-12)
    return actual == expected


def test_every_candidate_is_classified():
    """A metric registered and not triaged fails here rather than going unswept."""
    classified = LOCATION | SPREAD | DIMENSIONLESS | set(UNCLASSIFIED)
    untriaged = CANDIDATES - classified

    assert not untriaged, (
        f"these metrics answer for a plain float column and no one has said how "
        f"scaling should move them: {sorted(untriaged)}"
    )


def test_the_classification_names_no_metric_that_is_gone():
    """The mirror: a name kept after its metric was removed hides a gap."""
    classified = LOCATION | SPREAD | DIMENSIONLESS | set(UNCLASSIFIED)

    assert not (classified - CANDIDATES), sorted(classified - CANDIDATES)


@pytest.mark.parametrize("name", sorted(LOCATION | SPREAD))
def test_a_metric_carrying_units_scales_with_the_column(name: str):
    if name not in CANDIDATES:
        pytest.skip(f"{name} is not registered")

    original = _measure(name, VALUES)
    scaled = _measure(name, [v * K for v in VALUES])

    assert _close(scaled, None if original is None else original * K), (
        f"'{name}' carries the units of its column, so multiplying every value "
        f"by {K} must multiply it by {K}: {original} -> {scaled}"
    )


@pytest.mark.parametrize("name", sorted(DIMENSIONLESS))
def test_a_unit_free_metric_does_not_move(name: str):
    if name not in CANDIDATES:
        pytest.skip(f"{name} is not registered")

    original = _measure(name, VALUES)
    scaled = _measure(name, [v * K for v in VALUES])

    assert _close(scaled, original), (
        f"'{name}' is unit-free, so multiplying every value by {K} must leave "
        f"it alone: {original} -> {scaled}"
    )
