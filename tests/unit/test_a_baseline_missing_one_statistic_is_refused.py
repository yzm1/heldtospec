"""A baseline that is nearly complete must be refused, not half-used.

Each detector needs its own statistics: Z-Score needs a mean and a standard
deviation, IQR needs both quartiles and a median, MAD needs a median and a
deviation. `BaselineStats` makes every one of them optional, because one model
serves all three -- so "an IQR baseline" and "a Z-Score baseline" are the same
type, distinguished only by which fields happen to be filled.

That puts the whole burden on one guard per detector, and each guard is a
chain of `or`. Mutation turned each `or` into an `and` and no test failed,
which is what a chain of alternatives looks like when only the all-missing
case is ever tried. The consequence is not a wrong verdict but a crash: past
the guard, `stats.q3 - stats.q1` on a `None` raises `TypeError` out of the
middle of a `watch` run, with a traceback naming arithmetic rather than the
baseline file that caused it.

Two ways a real baseline arrives partly filled:

* **Changing `algorithm:`.** Baselines are keyed by metric, not by algorithm.
  A history learned under `zscore` has a mean and a median but no quartiles;
  point IQR at it and two of the three required fields are absent. Every
  crossing is exercised below, because switching algorithm is a one-line
  config edit and must degrade to "no baseline yet", not to a stack trace.
* **The file itself.** Baselines are JSON on disk, documented and meant to be
  readable. Anything that writes or edits one -- a merge, a truncation, a
  hand-edit, a generator -- can leave a single field out, and the model will
  accept it without complaint.

So the second set of rows drops exactly one required field at a time. One
missing statistic is the case the `or` chain exists for, and the case where an
`and` would sail straight through.
"""

from __future__ import annotations

import pytest

from heldtospec.anomaly.detectors import get_detector
from heldtospec.anomaly.models import (
    AnomalyConfig,
    Baseline,
    BaselineStats,
    MetricIdentity,
)

IDENTITY = MetricIdentity(
    dataset="orders", check_name="volume", metric_name="row_count"
)

#: Enough observations for every detector to fill in everything it knows how
#: to compute, so that a field missing below is missing by design.
HISTORY = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0]

#: What each detector reads, and the name it uses when it has to give up.
REQUIRED = {
    "zscore": (("mean", "stddev"), "Z-Score"),
    "iqr": (("q1", "q3", "median"), "IQR"),
    "mad": (("median", "mad"), "MAD"),
}

ALGORITHMS = sorted(REQUIRED)


def _judge(algorithm: str, stats: BaselineStats):
    return get_detector(algorithm).detect(
        999.0, Baseline(identity=IDENTITY, stats=stats), AnomalyConfig()
    )


class TestTheStatisticsEachDetectorFillsIn:
    """Guard: the rows below assert what is *absent*, so first pin what is
    present. If `learn` ever started filling in every field, the crossings
    would stop crossing anything and would pass without testing."""

    @pytest.mark.parametrize("algorithm", ALGORITHMS)
    def test_learn_supplies_everything_its_own_detector_needs(self, algorithm: str):
        stats = get_detector(algorithm).learn(HISTORY)
        fields, _name = REQUIRED[algorithm]

        missing = [f for f in fields if getattr(stats, f) is None]
        assert not missing, f"{algorithm}.learn left {missing} unset"

    @pytest.mark.parametrize("algorithm", ALGORITHMS)
    def test_and_it_judges_against_its_own_baseline(self, algorithm: str):
        result = _judge(algorithm, get_detector(algorithm).learn(HISTORY))

        assert "Insufficient" not in result.message


class TestChangingTheAlgorithmUnderAnExistingBaseline:
    """A one-line config edit must degrade, not raise."""

    @pytest.mark.parametrize(
        ("learned_by", "read_by"),
        [(a, b) for a in ALGORITHMS for b in ALGORITHMS if a != b],
    )
    def test_the_new_algorithm_reports_no_baseline(self, learned_by: str, read_by: str):
        stats = get_detector(learned_by).learn(HISTORY)

        result = _judge(read_by, stats)

        assert result.is_anomaly is False
        assert result.severity == "info"
        assert result.score == 0.0
        assert f"Insufficient baseline data for {REQUIRED[read_by][1]}" in (
            result.message
        )

    @pytest.mark.parametrize(
        ("learned_by", "read_by"),
        [(a, b) for a in ALGORITHMS for b in ALGORITHMS if a != b],
    )
    def test_and_at_least_one_statistic_really_is_absent(
        self, learned_by: str, read_by: str
    ):
        """Non-vacuity: the refusal must be caused by a gap, not by luck."""
        stats = get_detector(learned_by).learn(HISTORY)
        fields, _name = REQUIRED[read_by]

        assert any(getattr(stats, f) is None for f in fields)


class TestOneFieldMissingFromAnOtherwiseCompleteBaseline:
    """The single-gap case: the `or` chain's whole reason to exist."""

    @pytest.mark.parametrize(
        ("algorithm", "dropped"),
        [(a, f) for a, (fields, _) in REQUIRED.items() for f in fields],
    )
    def test_the_detector_gives_up_rather_than_computing_with_a_none(
        self, algorithm: str, dropped: str
    ):
        complete = get_detector(algorithm).learn(HISTORY)
        damaged = complete.model_copy(update={dropped: None})

        result = _judge(algorithm, damaged)

        assert result.is_anomaly is False
        assert f"Insufficient baseline data for {REQUIRED[algorithm][1]}" in (
            result.message
        )

    @pytest.mark.parametrize(
        ("algorithm", "dropped"),
        [(a, f) for a, (fields, _) in REQUIRED.items() for f in fields],
    )
    def test_and_every_other_required_field_was_still_there(
        self, algorithm: str, dropped: str
    ):
        """Non-vacuity again: exactly one gap, so a guard that only catches
        the all-missing case is the one being measured."""
        complete = get_detector(algorithm).learn(HISTORY)
        damaged = complete.model_copy(update={dropped: None})
        fields, _name = REQUIRED[algorithm]

        still_present = [f for f in fields if getattr(damaged, f) is not None]
        assert still_present == [f for f in fields if f != dropped]


def test_the_model_accepts_a_baseline_with_a_missing_statistic():
    """Why the guard is the only line of defence.

    Nothing upstream rejects this shape: every statistic on `BaselineStats` is
    optional, so a JSON baseline missing one field loads without error and
    reaches the detector looking like any other.
    """
    stats = BaselineStats.model_validate({"sample_count": 10, "q1": 1.0})

    assert (stats.q3, stats.median, stats.mean) == (None, None, None)
