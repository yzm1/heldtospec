"""What each detector takes away from a sample of observations.

`learn` is the half of anomaly detection that nobody watches. `detect` is
argued about because it produces the alert; `learn` quietly decides what
"normal" is, days earlier, and every judgement afterwards is measured against
whatever it wrote down. The suite asserted one thing about it -- that
`sample_count` matched the list it was given -- so the statistics themselves
were free.

Mutation confirmed it: the whole of `IQRDetector`'s hand-rolled quantile
survived. Its index arithmetic could be shifted, its interpolation weights
reversed, its end-of-array guard loosened, and nothing failed.

Two oracles are used here, deliberately not the code under test:

* the quartiles are checked against `statistics.quantiles(method="inclusive")`,
  a different implementation of the same definition, over random samples. A
  hand-rolled quantile that agrees with the standard library on 200 random
  shapes is a quantile; one checked only against numbers this file wrote down
  is a transcription.
* the small-sample cases carry *predicted* values, worked out from the
  definition rather than read off a run.

The smallest samples get their own tests because they are where the branches
are. One observation is the only input that reaches the end-of-array return in
the quantile; two is the boundary between "enough to compute a spread" and
"not enough", and getting that wrong does not raise -- it silently reports
every later value as unjudgeable.
"""

from __future__ import annotations

import math
import random
import statistics

import pytest

from heldtospec.anomaly.detectors import get_detector
from heldtospec.anomaly.models import AnomalyConfig, Baseline, MetricIdentity

IDENTITY = MetricIdentity(
    dataset="orders", check_name="freshness", metric_name="row_count"
)

ALGORITHMS = ["zscore", "iqr", "mad"]


def _baseline(algorithm: str, values: list[float]) -> Baseline:
    return Baseline(identity=IDENTITY, stats=get_detector(algorithm).learn(values))


class TestAnEmptySample:
    """Nothing observed means nothing claimed."""

    @pytest.mark.parametrize("algorithm", ALGORITHMS)
    def test_no_statistic_is_invented(self, algorithm: str):
        stats = get_detector(algorithm).learn([])

        assert stats.sample_count == 0
        assert (stats.mean, stats.stddev, stats.median, stats.q1, stats.q3) == (
            None,
            None,
            None,
            None,
            None,
        )

    @pytest.mark.parametrize("algorithm", ALGORITHMS)
    def test_and_nothing_can_be_judged_against_it(self, algorithm: str):
        result = get_detector(algorithm).detect(
            999.0, _baseline(algorithm, []), AnomalyConfig()
        )

        assert result.is_anomaly is False
        assert "Insufficient baseline" in result.message


class TestASingleObservation:
    """One reading: a location, no spread.

    This is also the only sample that reaches the quantile's end-of-array
    return, where `i` cannot advance past the last index. Both of that guard's
    mutants leave the array read one place past its end, so the assertion that
    matters is that this does not raise at all.
    """

    def test_zscore_keeps_the_value_as_the_mean(self):
        stats = get_detector("zscore").learn([7.0])

        assert (stats.sample_count, stats.mean, stats.stddev) == (1, 7.0, 0.0)
        assert (stats.min, stats.max) == (7.0, 7.0)

    def test_iqr_collapses_both_quartiles_onto_it(self):
        stats = get_detector("iqr").learn([7.0])

        assert (stats.q1, stats.median, stats.q3) == (7.0, 7.0, 7.0)

    def test_mad_records_no_deviation(self):
        stats = get_detector("mad").learn([7.0])

        assert (stats.median, stats.mad) == (7.0, 0.0)

    @pytest.mark.parametrize("algorithm", ALGORITHMS)
    def test_a_different_value_is_then_an_anomaly(self, algorithm: str):
        """A one-sample baseline is a flat baseline, and every detector treats
        a departure from a flat baseline as the strongest signal it has.

        `min_samples` is the caller's gate, not the detector's, so a detector
        handed a single observation still has to answer coherently.
        """
        result = get_detector(algorithm).detect(
            8.0, _baseline(algorithm, [7.0]), AnomalyConfig()
        )

        assert result.is_anomaly is True
        assert result.severity == "high"
        assert math.isinf(result.score)


class TestTwoObservations:
    """The boundary where a spread becomes computable.

    A sample of two has a real mean and a real standard deviation; a sample of
    one does not. `ZScoreDetector.learn` splits on `n < 2`, and moving that
    boundary by one costs no error and no warning -- the two-sample baseline
    would simply record `mean=None`, and every value checked against it
    afterwards would come back "Insufficient baseline data for Z-Score" while
    looking perfectly well-formed on disk.
    """

    def test_the_spread_of_two_values_is_computed(self):
        stats = get_detector("zscore").learn([4.0, 6.0])

        assert stats.mean == 5.0
        # Sample standard deviation (n-1): sqrt(((4-5)^2 + (6-5)^2) / 1).
        assert stats.stddev == pytest.approx(math.sqrt(2.0))
        assert stats.median == 5.0

    def test_and_the_baseline_is_usable(self):
        """The consequence, stated where an operator would meet it."""
        baseline = _baseline("zscore", [4.0, 6.0])

        result = get_detector("zscore").detect(5.0, baseline, AnomalyConfig())

        assert "Insufficient" not in result.message
        assert result.expected_range is not None


class TestTheQuartiles:
    """`IQRDetector` computes its own quantiles; they must be quantiles.

    There is no numpy here, so `learn` interpolates linearly between the two
    order statistics straddling the requested position -- the same definition
    the standard library calls "inclusive". That makes the standard library a
    genuinely independent oracle rather than a restatement.
    """

    def test_the_interpolated_case(self):
        """Four values put both quartiles between two observations.

        q1 sits at index 0.75 of [1, 2, 3, 4], so it is 1*0.25 + 2*0.75; q3
        sits at index 2.25, so it is 3*0.75 + 4*0.25. Both weights and both
        indices are predicted from the definition.
        """
        stats = get_detector("iqr").learn([1.0, 2.0, 3.0, 4.0])

        assert stats.q1 == pytest.approx(1.75)
        assert stats.q3 == pytest.approx(3.25)
        assert stats.median == 2.5

    def test_the_exact_case(self):
        """Five values land q1 and q3 exactly on an observation."""
        stats = get_detector("iqr").learn([1.0, 2.0, 3.0, 4.0, 5.0])

        assert (stats.q1, stats.median, stats.q3) == (2.0, 3.0, 4.0)

    def test_order_of_arrival_does_not_matter(self):
        """`learn` sorts; a quartile that depended on input order would not
        be a quartile, and metric history arrives in run order."""
        ascending = get_detector("iqr").learn([1.0, 2.0, 3.0, 4.0])
        shuffled = get_detector("iqr").learn([3.0, 1.0, 4.0, 2.0])

        assert (shuffled.q1, shuffled.q3) == (ascending.q1, ascending.q3)

    def test_they_agree_with_the_standard_library_on_random_samples(self):
        """The oracle: a second implementation of the same definition.

        Random shapes and sizes, so the agreement is not a property of one
        hand-picked list. Sizes start at two because `statistics.quantiles`
        requires at least two points -- the single-observation case is
        asserted directly above.
        """
        rng = random.Random(20260905)

        for _ in range(200):
            values = [rng.uniform(-1000.0, 1000.0) for _ in range(rng.randint(2, 40))]
            stats = get_detector("iqr").learn(values)
            q1, _median, q3 = statistics.quantiles(values, n=4, method="inclusive")

            assert stats.q1 == pytest.approx(q1), values
            assert stats.q3 == pytest.approx(q3), values

    def test_the_quartiles_bracket_the_median(self):
        """An ordering property no amount of index arithmetic may break."""
        rng = random.Random(9)

        for _ in range(50):
            values = [rng.uniform(0.0, 1.0) for _ in range(rng.randint(2, 30))]
            stats = get_detector("iqr").learn(values)

            assert stats.min <= stats.q1 <= stats.median <= stats.q3 <= stats.max


class TestTheMedianAbsoluteDeviation:
    """MAD is chosen over stddev because one bad reading must not move it."""

    def test_an_extreme_value_does_not_move_it(self):
        """Deviations from the median of [1, 2, 3, 4, 100] are
        [2, 1, 0, 1, 97]; their median is 1. Their *mean* is 20.2, which is
        what a detector that reached for the wrong average would record --
        and a baseline twenty times too wide raises no alerts at all.
        """
        stats = get_detector("mad").learn([1.0, 2.0, 3.0, 4.0, 100.0])

        assert stats.median == 3.0
        assert stats.mad == 1.0

    def test_a_baseline_that_never_varied_has_no_deviation(self):
        stats = get_detector("mad").learn([5.0] * 20)

        assert (stats.median, stats.mad) == (5.0, 0.0)
