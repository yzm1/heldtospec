"""What `sensitivity` means, exactly, to each anomaly detector.

`anomaly/detectors.py` decides whether `heldtospec watch` raises an alert, and
a mutation baseline killed 46 of 90 -- the lowest of any module measured in
`docs/TESTING_STRATEGY.md`, at a reach of one test file. The surviving half
was almost entirely the *numbers*: which multiplier each `sensitivity` maps
to, where the anomaly boundary sits, and where the severity bands step.

Those numbers are the whole meaning of a configuration option. `sensitivity:
high` is a promise about how far a value may drift before somebody is woken
up, and nothing asserted what it was. Every multiplier in all three detectors
could be changed without a test noticing.

The multipliers are read back through `expected_range` rather than by calling
the private lookup, because the range is what the detector *published* -- a
test against the private method would still pass if the value it returned
stopped being used.

Boundaries are inclusive-of-normal throughout: each detector asks whether the
deviation *exceeds* its threshold, so a value sitting exactly on it is normal.
That is the reading `>` gives and the one an operator gets, and it is the
single input where `>` and `>=` disagree.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from heldtospec.anomaly.detectors import get_detector
from heldtospec.anomaly.models import (
    AnomalyConfig,
    Baseline,
    BaselineStats,
    MetricIdentity,
)

MEAN = 100.0
STDDEV = 10.0
MEDIAN = 100.0
MAD = 5.0
Q1, Q3 = 90.0, 110.0
IQR = Q3 - Q1

#: The documented multipliers. Only the three `AnomalyConfig.sensitivity`
#: accepts: the field is `Literal["low", "medium", "high"]`, so the trailing
#: `return <default>` in each lookup cannot be reached through a validated
#: config -- see `TestTheUnreachableDefault` at the end.
ZSCORE_THRESHOLDS = {"low": 3.0, "medium": 2.0, "high": 1.5}
IQR_K = {"low": 3.0, "medium": 1.5, "high": 1.0}
MAD_THRESHOLDS = {"low": 3.5, "medium": 2.5, "high": 2.0}


def baseline() -> Baseline:
    return Baseline(
        identity=MetricIdentity(
            dataset="orders", check_name="nightly", metric_name="row_count", column=None
        ),
        stats=BaselineStats(
            sample_count=30,
            mean=MEAN,
            stddev=STDDEV,
            median=MEDIAN,
            mad=MAD,
            q1=Q1,
            q3=Q3,
            last_updated=datetime.now(timezone.utc),
        ),
    )


def detect(algorithm: str, value: float, sensitivity: str = "medium"):
    return get_detector(algorithm).detect(
        value, baseline(), AnomalyConfig(sensitivity=sensitivity, algorithm=algorithm)
    )


class TestWhatSensitivityBuys:
    @pytest.mark.parametrize(("sensitivity", "threshold"), ZSCORE_THRESHOLDS.items())
    def test_zscore_publishes_its_threshold_in_the_expected_range(
        self, sensitivity, threshold
    ):
        """`expected_range` is `mean +/- threshold * stddev`, so the range the
        detector reports says exactly which multiplier it used."""
        result = detect("zscore", MEAN, sensitivity)

        assert result.expected_range == pytest.approx(
            (MEAN - threshold * STDDEV, MEAN + threshold * STDDEV)
        )

    @pytest.mark.parametrize(("sensitivity", "k"), IQR_K.items())
    def test_iqr_publishes_its_k_in_the_expected_range(self, sensitivity, k):
        result = detect("iqr", MEDIAN, sensitivity)

        assert result.expected_range == pytest.approx((Q1 - k * IQR, Q3 + k * IQR))

    @pytest.mark.parametrize(("sensitivity", "threshold"), MAD_THRESHOLDS.items())
    def test_mad_publishes_its_threshold_in_the_expected_range(
        self, sensitivity, threshold
    ):
        result = detect("mad", MEDIAN, sensitivity)

        assert result.expected_range == pytest.approx(
            (MEDIAN - threshold * MAD, MEDIAN + threshold * MAD)
        )

    def test_a_higher_sensitivity_is_a_narrower_range(self):
        """The property behind the numbers, so the table cannot drift into
        something that is internally consistent and backwards."""
        for algorithm in ("zscore", "iqr", "mad"):
            wide = detect(algorithm, MEAN, "low").expected_range
            narrow = detect(algorithm, MEAN, "high").expected_range

            assert narrow[0] > wide[0] and narrow[1] < wide[1], algorithm


class TestTheBoundaryIsNormal:
    """Each detector asks whether the deviation *exceeds* its threshold."""

    def test_a_zscore_exactly_on_the_threshold_is_not_an_anomaly(self):
        value = MEAN + ZSCORE_THRESHOLDS["medium"] * STDDEV

        assert detect("zscore", value).is_anomaly is False

    def test_a_zscore_just_past_it_is(self):
        value = MEAN + ZSCORE_THRESHOLDS["medium"] * STDDEV + 0.01

        assert detect("zscore", value).is_anomaly is True

    def test_a_value_exactly_on_the_iqr_bound_is_not_an_anomaly(self):
        assert detect("iqr", Q3 + IQR_K["medium"] * IQR).is_anomaly is False

    def test_a_value_just_past_the_iqr_bound_is(self):
        assert detect("iqr", Q3 + IQR_K["medium"] * IQR + 0.01).is_anomaly is True

    def test_a_mad_score_exactly_on_the_threshold_is_not_an_anomaly(self):
        assert (
            detect("mad", MEDIAN + MAD_THRESHOLDS["medium"] * MAD).is_anomaly is False
        )

    def test_a_mad_score_just_past_it_is(self):
        value = MEDIAN + MAD_THRESHOLDS["medium"] * MAD + 0.01

        assert detect("mad", value).is_anomaly is True


class TestWhereTheSeverityBandsStep:
    """`low` until 1.5x the threshold, `medium` until 2x, `high` beyond."""

    @pytest.mark.parametrize(
        ("factor", "expected"),
        [
            (1.01, "low"),
            (1.5, "low"),
            (1.51, "medium"),
            (2.0, "medium"),
            (2.01, "high"),
        ],
    )
    def test_zscore_severity(self, factor, expected):
        value = MEAN + ZSCORE_THRESHOLDS["medium"] * factor * STDDEV

        assert detect("zscore", value).severity == expected

    @pytest.mark.parametrize(
        ("factor", "expected"),
        [
            (1.01, "low"),
            (1.5, "low"),
            (1.51, "medium"),
            (2.0, "medium"),
            (2.01, "high"),
        ],
    )
    def test_mad_severity(self, factor, expected):
        value = MEDIAN + MAD_THRESHOLDS["medium"] * factor * MAD

        assert detect("mad", value).severity == expected

    def test_a_value_inside_the_range_has_no_severity_at_all(self):
        """`info` rather than `low`: nothing happened, so there is no band."""
        for algorithm in ("zscore", "iqr", "mad"):
            assert detect(algorithm, MEAN).severity == "info", algorithm


class TestTheScoreIsTheDeviation:
    def test_a_zscore_is_signed(self):
        """A value below the baseline scores negative. `abs()` is applied to
        the comparison, not to the number reported."""
        assert detect("zscore", MEAN - 2 * STDDEV).score == pytest.approx(-2.0)
        assert detect("zscore", MEAN + 2 * STDDEV).score == pytest.approx(2.0)

    def test_a_mad_score_is_the_distance_over_the_deviation(self):
        assert detect("mad", MEDIAN + 3 * MAD).score == pytest.approx(3.0)

    def test_a_zscore_of_zero_is_a_value_at_the_mean(self):
        assert detect("zscore", MEAN).score == pytest.approx(0.0)


class TestTheUnreachableDefault:
    """Each lookup ends with a bare `return <default>` that config cannot reach.

    `AnomalyConfig.sensitivity` is `Literal["low", "medium", "high"]`, so an
    unrecognised value is refused by the model before any detector sees it.
    The fallback is defensive against a caller building a config another way,
    which is a real possibility for a library -- so it is exercised directly
    here rather than left as a line nobody has ever run, and pinned to the same
    value as `medium` so the two cannot drift apart unnoticed.
    """

    @pytest.mark.parametrize(
        ("algorithm", "table"),
        [
            ("zscore", ZSCORE_THRESHOLDS),
            ("iqr", IQR_K),
            ("mad", MAD_THRESHOLDS),
        ],
    )
    def test_an_unrecognised_sensitivity_falls_back_to_medium(self, algorithm, table):
        detector = get_detector(algorithm)
        lookup = getattr(detector, "_get_threshold", None) or detector._get_k

        assert lookup("something-else") == table["medium"]

    def test_the_model_refuses_it_in_the_first_place(self):
        """Why the fallback is defensive rather than load-bearing."""
        import pydantic

        with pytest.raises(pydantic.ValidationError):
            AnomalyConfig(sensitivity="something-else")
