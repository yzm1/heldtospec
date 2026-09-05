"""How far outside its bounds a value fell, and what IQR calls that.

Once `IQRDetector` has decided a value is anomalous, two more numbers reach
the operator, and mutation left both of them free:

* the **score** -- signed, in units of IQR from the median. It is the column
  runs get sorted by and the number a threshold gets set against.
* the **severity band** -- low, medium or high, chosen by how far past the
  nearer bound the value landed, measured in IQRs.

Neither is checked by asking whether a value is anomalous, which is what the
suite asked. `(value - median) / iqr` could add instead of subtract, or
multiply instead of divide, and every "is this an anomaly" test still passed;
so could the distance to the bounds, and so could both band edges.

The baseline below is chosen so the arithmetic is exact in binary and so that
**both bounds are positive**. That matters: with a lower bound at -5, `value -
lower` and `value + lower` are close enough that a sign error survives the
`min()`. Here the two differ enough for every step to be observable.

    q1 = 100   q3 = 140   median = 120   IQR = 40
    sensitivity: medium -> k = 1.5
    bounds = 100 - 60 = 40  and  140 + 60 = 200

The band edges are asserted from the normal side. A value exactly one IQR past
the bound is *low*, exactly two is *medium* -- the code asks whether the factor
*exceeds* each edge, and those two inputs are the only ones where `>` and `>=`
disagree.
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

Q1, Q3, MEDIAN = 100.0, 140.0, 120.0
IQR = Q3 - Q1  # 40.0
LOWER, UPPER = 40.0, 200.0  # q1 - 1.5*iqr, q3 + 1.5*iqr

BASELINE = Baseline(
    identity=IDENTITY,
    stats=BaselineStats(sample_count=30, q1=Q1, q3=Q3, median=MEDIAN, min=Q1, max=Q3),
)


def _judge(value: float):
    return get_detector("iqr").detect(value, BASELINE, AnomalyConfig())


def test_the_bounds_are_what_this_file_assumes():
    """Guard: every expected number below is derived from these two."""
    assert _judge(MEDIAN).expected_range == (LOWER, UPPER)


class TestTheScore:
    """Signed distance from the median, in IQRs.

    Sign carries direction -- a run that dropped to a third of its usual
    volume and one that tripled are not the same incident, and the score is
    the only field that distinguishes them. `is_anomaly` is `True` for both.
    """

    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            (240.0, 3.0),  # (240 - 120) / 40
            (20.0, -2.5),  # (20 - 120) / 40
            (MEDIAN, 0.0),  # the median itself
            (160.0, 1.0),  # one IQR above, and not an anomaly
        ],
    )
    def test_it_counts_iqrs_from_the_median(self, value: float, expected: float):
        assert _judge(value).score == pytest.approx(expected)

    def test_a_value_below_the_median_scores_negative(self):
        """Stated on its own because it is the assertion a `-` turned `+`
        cannot satisfy however the magnitudes are arranged."""
        assert _judge(20.0).score < 0
        assert _judge(240.0).score > 0

    def test_a_value_at_neither_bound_is_not_an_anomaly(self):
        """Guard: the score is reported for normal values too, so the rows
        above are not all anomalies by construction."""
        assert _judge(160.0).is_anomaly is False


class TestTheSeverityBands:
    """Distance past the *nearer* bound, in IQRs.

    The nearer bound is the one the value crossed. Measuring from the far
    bound instead -- an easy transposition, and one the mutation survived --
    inflates every severity: the 240 below would be reported as `high`, five
    IQRs out, when it has just barely left the normal range.
    """

    @pytest.mark.parametrize(
        ("value", "factor", "severity"),
        [
            # Above the upper bound of 200.
            (210.0, 0.25, "low"),
            (240.0, 1.0, "low"),  # exactly one IQR out: still low
            (250.0, 1.25, "medium"),
            (280.0, 2.0, "medium"),  # exactly two IQRs out: still medium
            (300.0, 2.5, "high"),
            # Below the lower bound of 40, where the distance to the far
            # bound is largest and a transposition shows up most clearly.
            (20.0, 0.5, "low"),
            (0.0, 1.0, "low"),
            (-10.0, 1.25, "medium"),
            (-40.0, 2.0, "medium"),
            (-60.0, 2.5, "high"),
        ],
    )
    def test_the_band_follows_the_distance_past_the_nearer_bound(
        self, value: float, factor: float, severity: str
    ):
        result = _judge(value)

        # The factor the code computes, restated from the definition, so a
        # failing row says which number moved rather than only which label.
        nearer = min(abs(value - LOWER), abs(value - UPPER))
        assert nearer / IQR == pytest.approx(factor), "the row's own arithmetic"

        assert result.is_anomaly is True
        assert result.severity == severity

    def test_a_normal_value_has_no_band_at_all(self):
        """Severity is `info` when nothing is wrong, whatever the bands say."""
        assert _judge(MEDIAN).severity == "info"

    def test_the_bands_are_monotone_in_distance(self):
        """A value further out is never reported as less severe.

        The bands are two independent `if`s rather than an elif chain, so
        their order is load-bearing; this is the property that order exists
        to produce.
        """
        rank = {"low": 0, "medium": 1, "high": 2}
        seen = [rank[_judge(UPPER + d).severity] for d in (1.0, 45.0, 81.0, 400.0)]

        assert seen == sorted(seen), seen
