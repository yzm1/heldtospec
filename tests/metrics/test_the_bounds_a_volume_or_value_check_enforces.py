"""What `stability_checks.py` counts as out of bounds, and at which value.

Three settings here decide whether a run goes red: `min_count` and
`max_count`, the hard floor and ceiling on row volume; `tolerance_percentage`,
the band either side of an expected count; and `threshold`, the Z-score past
which a value is anomalous. All four are numbers a user writes down, and
mutation found every comparison against them undefended -- the same shape
already recorded for `metrics/stats.py` and `metrics/temporal.py`.

A volume gate is set at a round number precisely because the count is expected
to sit near it. `min_count: 1000` on a feed that delivers exactly a thousand
rows is not a hypothetical: it is the ordinary Tuesday this metric exists to
pass. Every bound here is asserted at its own value and one row either side.

The Z-score threshold uses the construction from
`test_the_line_a_stats_metric_draws`: the metric publishes the score it
computed, and the score does not depend on the threshold, so the threshold is
configured to be exactly the score. That is the single input where `>` and
`>=` disagree.

Beside the bounds are two things the bounds cannot say on their own. The
`anomaly_reasons` list is what a user reads to learn *why* a volume was
flagged, and it deliberately suppresses the tolerance line when a hard bound
already fired -- otherwise every hard-bound breach would be reported twice,
once in the words the user configured and once in a percentage they did not.
And `_parse_threshold` reads a cutoff out of a registered metric name, which
must stay silent for the ordinary names that carry no cutoff at all.

**Argued equivalent, and left alive.** Eight mutants survive here on purpose,
all for the same underlying reason: the branch they sit in has already been
made unreachable by a guard above it.

* `if count > 0`, guarding the read of the last value, is preceded by an early
  return on `count == 0`.
* `mean_val_any is not None and isinstance(mean_val_any, (int, float))`, and
  the same pair for the deviation. The series reaching them was cast to
  `Float64` and had its nulls dropped, and holds at least three values, so
  both operands are always true and `and` and `or` agree. `float('nan')` is an
  instance of `float`, so a non-finite statistic passes here too -- it is
  caught by the `isfinite` branch further down, which is tested.
* `std_val is None or mean_val is None or last_value is None`, for the same
  reason: none of the three can be `None` at that point, so the whole
  condition is constant and its operator does not matter.
* In the `expected_count == 0` branch, every arithmetic mutant of
  `int(expected_count * (1 + tolerance_percentage / 100.0))` yields the same
  `0`, because the multiplicand is zero. That expression is a longhand way of
  writing the `0` the comment above it describes.
"""

from __future__ import annotations

import logging

import polars as pl
import pytest

from heldtospec.metrics.stability_checks import ValueAnomalyZScore, volume_anomaly


def _rows(count: int) -> pl.LazyFrame:
    return pl.LazyFrame({"x": list(range(count))})


def _volume(count: int, **kwargs):
    return volume_anomaly(_rows(count), **kwargs)


class TestTheHardFloor:
    """`min_count`, at exactly the count it names."""

    def test_exactly_the_minimum_is_acceptable(self):
        result = _volume(100, min_count=100)

        assert result.value is False
        assert result.details["is_below_min"] is False

    def test_one_row_short_is_not(self):
        result = _volume(99, min_count=100)

        assert result.value is True
        assert result.details["is_below_min"] is True

    def test_one_row_over_is_acceptable(self):
        assert _volume(101, min_count=100).value is False

    def test_the_floor_is_reported_as_the_acceptable_minimum(self):
        assert _volume(100, min_count=100).details["min_acceptable"] == 100


class TestTheHardCeiling:
    """`max_count`, the same question the other way up."""

    def test_exactly_the_maximum_is_acceptable(self):
        result = _volume(100, max_count=100)

        assert result.value is False
        assert result.details["is_above_max"] is False

    def test_one_row_over_is_not(self):
        result = _volume(101, max_count=100)

        assert result.value is True
        assert result.details["is_above_max"] is True

    def test_one_row_short_is_acceptable(self):
        assert _volume(99, max_count=100).value is False


class TestTheToleranceBand:
    """`expected_count` with `tolerance_percentage`, at both edges.

    Ten per cent either side of a hundred is the closed range [90, 110]. The
    edges are inside it -- a feed running exactly ten per cent light is
    running within its stated tolerance, which is what "tolerance" means.
    """

    BAND = {"expected_count": 100, "tolerance_percentage": 10.0}

    def test_the_band_is_the_one_this_class_assumes(self):
        """Guard: the rows below are only edges if these are the bounds."""
        details = _volume(100, **self.BAND).details

        assert (details["min_acceptable"], details["max_acceptable"]) == (90, 110)

    @pytest.mark.parametrize("count", [90, 100, 110])
    def test_inside_the_band_including_its_edges(self, count: int):
        result = _volume(count, **self.BAND)

        assert result.value is False, f"{count} rows is inside [90, 110]"
        assert result.details["is_outside_tolerance"] is False

    @pytest.mark.parametrize("count", [89, 111])
    def test_one_row_outside_either_edge(self, count: int):
        result = _volume(count, **self.BAND)

        assert result.value is True
        assert result.details["is_outside_tolerance"] is True

    def test_the_deviation_is_reported_as_a_signed_percentage(self):
        """Direction matters: a feed that halved and one that doubled are not
        the same incident, and this is the field that tells them apart."""
        assert _volume(90, **self.BAND).details["deviation_percentage"] == -10.0
        assert _volume(110, **self.BAND).details["deviation_percentage"] == 10.0

    def test_expecting_nothing_and_getting_nothing_is_not_an_anomaly(self):
        result = _volume(0, expected_count=0)

        assert result.value is False
        assert result.details["deviation_percentage"] == 0.0

    def test_expecting_nothing_and_getting_something_is(self):
        """No tolerance percentage of zero is anything but zero, so the
        deviation is reported as infinite rather than as a division."""
        result = _volume(5, expected_count=0)

        assert result.value is True
        assert result.details["deviation_percentage"] == float("inf")
        assert result.details["max_acceptable"] == 0


class TestWhyItSaysTheVolumeWasFlagged:
    """`anomaly_reasons`, and the one line it deliberately withholds.

    A count below a hard floor is usually outside the tolerance band as well.
    Reporting both would tell the user the same fact twice -- once in the words
    they configured, once as a percentage they did not -- so the tolerance line
    is suppressed when a hard bound has already fired. That suppression is a
    conjunction with a negation in it, and all three of its mutants survived.
    """

    def test_a_breach_of_the_floor_is_reported_once(self):
        result = _volume(50, expected_count=100, min_count=60)

        assert result.details["is_below_min"] is True
        assert result.details["is_outside_tolerance"] is True, (
            "the fixture must breach both, or there is nothing to suppress"
        )
        assert result.details["anomaly_reasons"] == [
            "Below minimum threshold (50 < 60)"
        ]

    def test_a_breach_of_the_ceiling_is_reported_once(self):
        result = _volume(200, expected_count=100, max_count=150)

        assert result.details["is_above_max"] is True
        assert result.details["is_outside_tolerance"] is True
        assert result.details["anomaly_reasons"] == [
            "Above maximum threshold (200 > 150)"
        ]

    def test_a_tolerance_breach_alone_is_reported_as_one(self):
        """The line is withheld only when something else already said it."""
        result = _volume(120, expected_count=100)

        assert result.details["anomaly_reasons"] == [
            "Outside expected tolerance (20.00% deviation from 100)"
        ]

    def test_a_floor_breach_with_no_expectation_configured(self):
        result = _volume(50, min_count=60)

        assert result.details["anomaly_reasons"] == [
            "Below minimum threshold (50 < 60)"
        ]

    def test_nothing_is_explained_when_nothing_is_wrong(self):
        result = _volume(100, expected_count=100, min_count=50, max_count=150)

        assert result.value is False
        assert "anomaly_reasons" not in result.details


class TestTheZScoreThreshold:
    """The cutoff past which the newest value is anomalous."""

    #: Ten flat readings and one jump, so the last value carries the score.
    SERIES = [10.0, 10.0, 10.0, 10.0, 12.0, 11.0, 10.0, 9.0, 10.0, 11.0, 50.0]

    @staticmethod
    def _run(values: list[float | None], **kwargs):
        return ValueAnomalyZScore()(pl.LazyFrame({"v": values}), **kwargs)

    def _score(self) -> float:
        """The score the metric computed, read back from what it published.

        A threshold high enough that nothing is flagged, so the score is the
        only thing being read.
        """
        return self._run(self.SERIES, threshold=1e9).details["z_score"]

    def test_a_score_exactly_at_the_threshold_is_not_an_anomaly(self):
        result = self._run(self.SERIES, threshold=self._score())

        assert result.value is False
        assert result.details["z_score"] == pytest.approx(self._score())

    def test_a_threshold_a_hair_below_it_is(self):
        """Non-vacuity: the row above must be measuring the boundary, not a
        threshold nothing could ever reach."""
        assert self._run(self.SERIES, threshold=self._score() * 0.999).value is True

    def test_three_values_are_enough_to_compute_a_score(self):
        """The documented minimum, and the boundary of the guard below it."""
        result = self._run([1.0, 2.0, 3.0])

        assert result.details["z_score"] is not None
        assert "reason" not in result.details

    def test_two_are_not(self):
        result = self._run([1.0, 2.0])

        assert result.details["z_score"] is None
        assert "less than 3" in result.details["reason"]

    def test_a_column_that_never_moves_is_not_anomalous(self):
        result = self._run([5.0] * 6)

        assert result.value is False
        assert "std is zero" in result.details["reason"]


class TestAValueThatIsNotAFiniteNumber:
    """A NaN made the verdict come back `False` -- checked, and fine.

    `nan > threshold` is False, so a column holding a NaN or an infinity
    produced `is_anomaly=False` and returned `False` as the metric's value.
    That value is what a rule gates on, so the run passed for a column the
    metric could not read at all:

        [10.0] * 10 + [1000.0]                 -> anomaly
        the same column with one NaN appended  -> not an anomaly

    Third instance of this failure in the codebase, after `outlier_count` and
    the skewness/kurtosis pair in `metrics/stats.py`, and answered the same
    way: unmeasurable is not fine. The check is `isfinite` on both statistics
    rather than `isnan` on either, because two values at opposite ends of the
    float range leave the mean finite and only the deviation infinite.
    """

    ANOMALOUS = [10.0] * 10 + [1000.0]

    @staticmethod
    def _run(values: list[float]):
        return ValueAnomalyZScore()(pl.LazyFrame({"v": values}))

    def test_the_clean_column_is_flagged(self):
        """Guard: without this the rows below prove nothing."""
        assert self._run(self.ANOMALOUS).value is True

    @pytest.mark.parametrize(
        "values",
        [
            [*ANOMALOUS, float("nan")],
            [*ANOMALOUS, float("inf")],
            [1e308, -1e308, 1.0, 2.0],
        ],
        ids=["nan", "infinity", "float extremes"],
    )
    def test_it_no_longer_answers_with_a_confident_no(self, values):
        result = self._run(values)

        assert result.value is not False, (
            "a non-finite statistic made the comparison False and the metric "
            "reported the column as fine"
        )
        assert result.value is None
        assert "not finite" in result.details["reason"]

    def test_the_reason_says_what_to_do_about_it(self):
        reason = self._run([*self.ANOMALOUS, float("nan")]).details["reason"]

        assert "NaN" in reason and "infinity" in reason
        assert "Filter or fill" in reason

    def test_an_ordinary_column_still_answers(self):
        """Guard against over-fixing."""
        result = self._run([1.0, 2.0, 3.0, 4.0, 5.0])

        assert result.value is False
        assert "reason" not in result.details


class TestReadingAThresholdOutOfAMetricName:
    """`..._threshold_3p5` is the legacy way to set the cutoff.

    It is kept for anyone who registered a subclass with such a name before
    the `threshold` parameter existed. The names that do *not* carry a cutoff
    -- which is all of them, normally -- must take the default without
    complaining, and a name that does carry one but cannot be read must say so.
    """

    @staticmethod
    def _parse(name: str) -> float:
        return ValueAnomalyZScore()._parse_threshold(name)

    def test_an_ordinary_name_takes_the_default(self):
        assert self._parse("value_anomaly_zscore") == 2.0

    def test_and_says_nothing_about_it(self, caplog):
        """Widening the "did this name carry a cutoff" test makes every
        ordinary registration log a warning about a threshold nobody wrote."""
        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            self._parse("value_anomaly_zscore")

        assert caplog.text == ""

    def test_a_name_that_carries_one_uses_it(self):
        assert self._parse("value_anomaly_zscore_threshold_3p5") == 3.5

    def test_an_unreadable_cutoff_falls_back_and_warns(self):
        assert self._parse("value_anomaly_zscore_threshold_abc") == 2.0

    def test_the_warning_names_the_registration_it_came_from(self, caplog):
        with caplog.at_level(logging.WARNING, logger="heldtospec"):
            self._parse("value_anomaly_zscore_threshold_abc")

        assert "value_anomaly_zscore_threshold_abc" in caplog.text

    def test_a_name_carrying_the_marker_twice_reads_the_last(self):
        """Undefined by any documentation, so pinned rather than argued: the
        rightmost cutoff wins, which is the one a reader's eye lands on."""
        assert self._parse("zscore_threshold_9_threshold_3p5") == 3.5
