"""Duplicate every row: counts double, proportions do not, and one ratio halves.

The other half of the scaling relation, and the sharper one. Scaling catches
an aggregate that mishandles magnitude; duplication catches an aggregate that
mishandles its *denominator*, which is how a percentage metric goes wrong
without ever erroring. A null rate that divides by the number of distinct
values instead of the number of rows returns a plausible number on every
ordinary frame and the wrong one here.

It is not scaling's mirror, and the differences are the interesting part:

  * `column_uniqueness_percentage` **halves**. Its numerator counts distinct
    values, which duplication leaves alone, over a denominator that doubles.
    A metric class of its own, and the one a naive "ratios are invariant"
    reading gets wrong.
  * Every sample-corrected moment **moves**. `column_stddev` divides by
    `n - 1`; duplication takes that to `2n - 1`, which is not twice `n - 1`.
    So stddev, skewness and kurtosis are excluded with that reason rather
    than asserted invariant, which is what a population-moment assumption
    would have done.
  * `outlier_count` **doubles**, and that is a prediction about IQR: the
    bounds come from quantiles, duplication preserves quantiles, so each
    outlier row is counted twice and the criterion is unmoved.

Each metric's class is predicted from what the metric means, never measured,
for the reason the scaling sweep gives: measuring it asserts whatever the code
currently does.

Two things about the fixture. Duplication is *in place* -- each row repeated
where it stands -- rather than the frame concatenated with itself, because
concatenation also permutes, and this relation is about the multiset, not the
order. And the column carries a repeat, a null and a far outlier on purpose:
with five distinct clean values, `column_null_percentage`, `outlier_count`
and `duplicate_row_count` are all zero, and "doubles" is satisfied by
`2 * 0 == 0`. `test_no_doubling_claim_is_vacuous` refuses that.
"""

from __future__ import annotations

import math

import polars as pl
import pytest

from heldtospec.capabilities import MetricInputMode
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.registry import _REGISTRY

#: A repeat (10.0 twice), a null, and a far outlier, so that the metrics whose
#: class is interesting answer with something other than zero.
VALUES: list[float | None] = [10.0, 11.0, 12.0, 10.0, 500.0, None]

#: Counts rows, so duplicating the rows doubles it.
DOUBLES = {"row_count", "column_sum", "outlier_count"}

#: A function of the value distribution, which duplication preserves exactly:
#: every value keeps its proportion of the whole.
UNCHANGED = {
    "column_mean",
    "column_median",
    "column_min",
    "column_max",
    "column_cardinality",
    "column_null_percentage",
    "column_entropy",
    "data_exists_in_slice",
    "zero_variance_check",
    "type_mismatch_check",
    "numeric_precision",
}

#: Distinct values over a row count: the numerator is untouched and the
#: denominator doubles.
HALVES = {"column_uniqueness_percentage"}

#: Excluded with a reason, so the exclusion is auditable rather than silent.
UNCLASSIFIED = {
    "column_stddev": "sample statistic; n-1 does not double when n does",
    "column_skewness": "sample-corrected moment; same denominator argument",
    "column_kurtosis": "sample-corrected moment; same denominator argument",
    "duplicate_row_count": "measures precisely what this transform introduces",
    "monotonic_check": (
        "order-sensitive: repeating a row in place turns a strictly increasing "
        "column into a non-strictly increasing one, so the answer depends on "
        "which strictness is meant"
    ),
    "sequence_gaps": "order-sensitive; a repeated row inserts a gap of zero",
    "row_count_range": "compares the row count against a configured range",
    "value_anomaly_zscore": "reads a stored baseline, not just this frame",
    "volume_anomaly": "reads a stored baseline, not just this frame",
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
    """Core-package metrics only.

    The registry grows when an optional package is installed, which makes an
    exhaustive sweep depend on the environment. `test_scaling_a_column_moves_
    the_right_metrics.py` carries the full reasoning.
    """
    target = meta.callable
    module = getattr(target, "__module__", None) or type(target).__module__
    return module.split(".", 1)[0] == "heldtospec"


def _frame(values: list[float | None]) -> pl.LazyFrame:
    return pl.LazyFrame({"col": values}, schema={"col": pl.Float64})


def _duplicated() -> pl.LazyFrame:
    """Every row twice, in place.

    `empty_as_null` is passed rather than defaulted because Polars 2.0 changes
    that default and the suite runs with `-W error`; `keep_nulls` stays on so
    the null row is duplicated like any other, which is the whole point of
    including it.
    """
    return _frame(VALUES).select(pl.col("col").repeat_by(2).explode(empty_as_null=True))


def _candidates() -> set[str]:
    discover_and_load_all_metrics()
    original = _frame(VALUES)
    found = set()
    for name, meta in _REGISTRY.items():
        if not _is_core(meta):
            continue
        if any(spec.get("required") for spec in (meta.parameters or {}).values()):
            continue
        if meta.input_mode is MetricInputMode.PREDICTOR_TARGET:
            continue
        try:
            outcome = meta.callable(original)
        except Exception:
            continue
        if outcome.error is None:
            found.add(name)
    return found


CANDIDATES = _candidates()


def _measure(name: str, frame: pl.LazyFrame):
    return _REGISTRY[name].callable(frame).value


def _close(actual, expected) -> bool:
    if actual is None or expected is None:
        return actual is expected
    if isinstance(actual, bool) or isinstance(expected, bool):
        return actual == expected
    if isinstance(actual, int | float) and isinstance(expected, int | float):
        return math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
    return actual == expected


def test_every_candidate_is_classified():
    """A metric registered and not triaged fails here rather than going unswept."""
    classified = DOUBLES | UNCHANGED | HALVES | set(UNCLASSIFIED)
    untriaged = CANDIDATES - classified

    assert not untriaged, (
        "these metrics answer for this column and no one has said how "
        f"duplicating every row should move them: {sorted(untriaged)}"
    )


def test_the_classification_names_no_metric_that_is_gone():
    """The mirror: a name kept after its metric was removed hides a gap."""
    classified = DOUBLES | UNCHANGED | HALVES | set(UNCLASSIFIED)

    assert not (classified - CANDIDATES), sorted(classified - CANDIDATES)


def test_the_transform_really_duplicates():
    """The relation is worthless if the fixture does not do what it says."""
    before = _frame(VALUES).collect()
    after = _duplicated().collect()

    assert after.height == before.height * 2
    assert after["col"].to_list()[:4] == [10.0, 10.0, 11.0, 11.0]
    assert sorted(after["col"].drop_nulls().to_list()) == sorted(
        v for v in VALUES for _ in range(2) if v is not None
    )


@pytest.mark.parametrize("name", sorted(DOUBLES))
def test_no_doubling_claim_is_vacuous(name):
    """`2 * 0 == 0` is true of every implementation, right or wrong."""
    if name not in CANDIDATES:
        pytest.skip(f"{name} is not registered")

    before = _measure(name, _frame(VALUES))

    assert before, f"{name} answers {before!r} here, so doubling proves nothing"


@pytest.mark.parametrize("name", sorted(DOUBLES))
def test_a_count_doubles(name):
    if name not in CANDIDATES:
        pytest.skip(f"{name} is not registered")

    before = _measure(name, _frame(VALUES))
    after = _measure(name, _duplicated())

    assert _close(after, before * 2), f"{name}: {before} -> {after}, expected doubling"


@pytest.mark.parametrize("name", sorted(UNCHANGED))
def test_a_distribution_statistic_does_not_move(name):
    if name not in CANDIDATES:
        pytest.skip(f"{name} is not registered")

    before = _measure(name, _frame(VALUES))
    after = _measure(name, _duplicated())

    assert _close(after, before), f"{name}: {before} -> {after}, expected no change"


@pytest.mark.parametrize("name", sorted(HALVES))
def test_a_distinct_over_total_ratio_halves(name):
    """The case a "ratios are invariant" reading gets wrong."""
    if name not in CANDIDATES:
        pytest.skip(f"{name} is not registered")

    before = _measure(name, _frame(VALUES))
    after = _measure(name, _duplicated())

    assert before, f"{name} answers {before!r} here, so halving proves nothing"
    assert _close(after, before / 2), f"{name}: {before} -> {after}, expected halving"
