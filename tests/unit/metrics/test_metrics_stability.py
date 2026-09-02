# tests/metrics/test_metrics_stability.py

import os
import sys
from unittest.mock import MagicMock, patch

import polars as pl
import pytest
from polars.exceptions import ComputeError

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from heldtospec.metrics.stability_checks import (
    CrossRunOutputStability,
    ValueAnomalyZScore,
    _distance,
    _numeric_series,
    _safe_distance,
)

METRICS_STABILITY_AVAILABLE = True

pytestmark = pytest.mark.skipif(
    not METRICS_STABILITY_AVAILABLE, reason="Stability check metrics not found"
)


@pytest.fixture
def cross_run_data_lf() -> pl.LazyFrame:  # Added return type hint
    return pl.LazyFrame({"final_score": [7.0, 7.5, 7.2, 7.3, None, 9.5]})


def test_cross_run_stability(cross_run_data_lf: pl.LazyFrame):  # Added type hint
    metric = CrossRunOutputStability()
    result = metric(cross_run_data_lf)
    # ASSERTED THE DEFECT: the metric returned value=None on every path while
    # putting stddev, range and drift in details, so a threshold on the
    # stability metric could never be evaluated. The value is the range now.
    assert result.value == pytest.approx(2.5)
    assert result.details["count"] == 5
    assert result.details["range"] == pytest.approx(2.5)
    assert result.details["drift"] == pytest.approx(2.5)
    assert result.details["stddev"] == pytest.approx(
        pl.Series([7.0, 7.5, 7.2, 7.3, 9.5]).std()
    )


def test_cross_run_stability_short(cross_run_data_lf: pl.LazyFrame):  # Added type hint
    metric = CrossRunOutputStability()
    result1 = metric(cross_run_data_lf.head(1))
    assert result1.value == 0.0  # one value has no spread
    assert result1.details["count"] == 1
    assert result1.details["range"] == 0.0
    assert result1.details["drift"] == 0.0
    assert result1.details["stddev"] == 0.0

    result0 = metric(cross_run_data_lf.head(0))
    assert result0.value is None  # nothing measured; carries an error
    assert result0.error is not None
    assert result0.details["count"] == 0
    assert result0.details["range"] is None
    assert result0.details["drift"] is None
    assert result0.details["stddev"] is None


@pytest.fixture
def zscore_metric_2p0() -> ValueAnomalyZScore:  # Added return type hint
    metric = ValueAnomalyZScore()
    # Ensure the name is set as if it came from config for threshold parsing
    metric.name = "value_anomaly_zscore_threshold_2p0"
    return metric


@pytest.fixture
def zscore_metric_1p0() -> ValueAnomalyZScore:  # Added return type hint
    metric = ValueAnomalyZScore()
    metric.name = "value_anomaly_zscore_threshold_1p0"
    return metric


@pytest.fixture
def anomaly_data_lf() -> pl.LazyFrame:  # Added return type hint
    return pl.LazyFrame({"value": [5.0, 5.5, 5.2, 5.3, 10.0]})


def test_value_anomaly_zscore_detected(
    anomaly_data_lf: pl.LazyFrame, zscore_metric_1p0: ValueAnomalyZScore
):  # Added type hints
    metric = zscore_metric_1p0
    result = metric(anomaly_data_lf)
    assert result.details["is_anomaly"] is True
    assert result.details["value"] == 10.0
    assert result.details["z_score"] == pytest.approx(1.7824, abs=1e-4)
    assert result.details["threshold"] == 1.0


def test_value_anomaly_zscore_not_detected(
    anomaly_data_lf: pl.LazyFrame, zscore_metric_2p0: ValueAnomalyZScore
):  # Added type hints
    metric = zscore_metric_2p0
    result = metric(anomaly_data_lf)
    assert result.details["is_anomaly"] is False
    assert result.details["z_score"] == pytest.approx(1.7824, abs=1e-4)
    assert result.details["threshold"] == 2.0


def test_value_anomaly_zscore_insufficient_data():
    metric = ValueAnomalyZScore()  # Uses default threshold
    df_short = pl.LazyFrame({"value": [5.0, 5.5]})
    result = metric(df_short)
    assert result.details["is_anomaly"] is False
    assert result.details["z_score"] is None
    # FIX: Updated assertion to match the actual, more detailed reason string
    assert (
        result.details["reason"]
        == "Insufficient data for Z-score (less than 3 non-null values)"
    )


# Additional tests for coverage


def test_cross_run_stability_no_columns():
    """Test CrossRunOutputStability with empty DataFrame (no columns)."""
    metric = CrossRunOutputStability()
    df_empty = pl.LazyFrame()
    result = metric(df_empty)

    assert result.details["count"] == 0
    assert result.details["stddev"] is None
    assert result.details["range"] is None
    assert result.details["drift"] is None
    assert result.error == "No columns in slice"


def test_cross_run_stability_non_numeric_column():
    """Test CrossRunOutputStability with non-numeric/temporal column."""
    metric = CrossRunOutputStability()
    df_string = pl.LazyFrame({"name": ["alice", "bob", "charlie"]})
    result = metric(df_string)

    assert result.details["count"] == 0
    assert result.details["stddev"] is None
    assert result.details["range"] is None
    assert result.details["drift"] is None
    assert "not numeric/temporal" in result.error


def test_cross_run_stability_cast_failure():
    """Test CrossRunOutputStability when cast to Float64 fails."""
    metric = CrossRunOutputStability()
    # Create a dataframe with struct data that can't be cast to Float64
    df_struct = pl.LazyFrame({"data": [{"x": 1}, {"x": 2}, {"x": 3}]})
    result = metric(df_struct)

    # Should handle the cast warning and continue
    assert result.value is None


def test_numeric_series_handles_polars_cast_failure():
    frame = MagicMock(spec=pl.LazyFrame)
    frame.select.side_effect = ComputeError("cannot cast")

    assert _numeric_series(frame, "value") is None


def test_distance_rejects_unsupported_values():
    with pytest.raises(TypeError, match="unsupported value types"):
        _distance(object(), object(), absolute=False)


def test_safe_distance_handles_missing_and_unsupported_values():
    assert (
        _safe_distance(None, 1, absolute=False, label="range", column="value") is None
    )
    assert (
        _safe_distance("end", "start", absolute=True, label="drift", column="value")
        is None
    )


def test_cross_run_stability_contains_unexpected_calculation_errors():
    frame = pl.LazyFrame({"value": [1.0, 2.0]})

    with patch(
        "heldtospec.metrics.stability_checks._numeric_series",
        side_effect=RuntimeError("calculation failed"),
    ):
        result = CrossRunOutputStability()(frame)

    assert result.value is None
    assert result.error == "Unexpected error: calculation failed"
    assert result.details["count"] == 0


def test_cross_run_stability_all_null_values():
    """Test CrossRunOutputStability when all values are null."""
    metric = CrossRunOutputStability()
    df_nulls = pl.LazyFrame({"value": [None, None, None]})
    result = metric(df_nulls)

    assert result.details["count"] == 0
    assert result.details["stddev"] is None
    assert result.details["range"] is None
    assert result.details["drift"] is None
    # Null type column is not numeric/temporal
    assert "not numeric/temporal" in result.error


def test_cross_run_stability_with_temporal_dates():
    """Test CrossRunOutputStability with date column."""
    import datetime

    metric = CrossRunOutputStability()
    df_dates = pl.LazyFrame(
        {
            "date_col": [
                datetime.date(2024, 1, 1),
                datetime.date(2024, 1, 5),
                datetime.date(2024, 1, 10),
            ]
        }
    )
    result = metric(df_dates)

    assert result.details["count"] == 3
    # Range should be in seconds: 9 days = 9 * 24 * 3600
    assert result.details["range"] == pytest.approx(9 * 24 * 3600)
    # Drift should be 9 days
    assert result.details["drift"] == pytest.approx(9 * 24 * 3600)


def test_cross_run_stability_with_datetimes():
    """Test CrossRunOutputStability with datetime column."""
    import datetime

    metric = CrossRunOutputStability()
    df_datetimes = pl.LazyFrame(
        {
            "datetime_col": [
                datetime.datetime(2024, 1, 1, 10, 0, 0),
                datetime.datetime(2024, 1, 1, 12, 0, 0),
                datetime.datetime(2024, 1, 1, 14, 0, 0),
            ]
        }
    )
    result = metric(df_datetimes)

    assert result.details["count"] == 3
    # Range: 4 hours = 4 * 3600 seconds
    assert result.details["range"] == pytest.approx(4 * 3600)
    # Drift: 4 hours
    assert result.details["drift"] == pytest.approx(4 * 3600)


def test_cross_run_stability_with_timedelta():
    """Test CrossRunOutputStability with timedelta column."""
    import datetime

    metric = CrossRunOutputStability()
    df_timedelta = pl.LazyFrame(
        {
            "td_col": [
                datetime.timedelta(hours=1),
                datetime.timedelta(hours=3),
                datetime.timedelta(hours=5),
            ]
        }
    )
    result = metric(df_timedelta)

    assert result.details["count"] == 3
    # Range: 4 hours
    assert result.details["range"] == pytest.approx(4 * 3600)
    # Drift: 4 hours
    assert result.details["drift"] == pytest.approx(4 * 3600)


def test_cross_run_stability_single_value_stddev():
    """Test that stddev is 0 for single non-null value."""
    metric = CrossRunOutputStability()
    df_single = pl.LazyFrame({"value": [5.0]})
    result = metric(df_single)

    assert result.details["count"] == 1
    assert result.details["stddev"] == 0.0
    assert result.details["range"] == 0.0
    assert result.details["drift"] == 0.0


def test_value_anomaly_zscore_no_columns():
    """Test ValueAnomalyZScore with empty DataFrame."""
    metric = ValueAnomalyZScore()
    df_empty = pl.LazyFrame()
    result = metric(df_empty)

    assert result.details["is_anomaly"] is None
    assert result.details["z_score"] is None
    assert result.details["value"] is None
    assert result.error == "No columns in slice"


def test_value_anomaly_zscore_non_numeric_column():
    """Test ValueAnomalyZScore with non-numeric column."""
    metric = ValueAnomalyZScore()
    df_string = pl.LazyFrame({"name": ["alice", "bob", "charlie"]})
    result = metric(df_string)

    assert result.details["is_anomaly"] is None
    assert result.details["z_score"] is None
    assert result.details["value"] is None
    assert "not numeric" in result.error


def test_value_anomaly_zscore_all_null_values():
    """Test ValueAnomalyZScore when all values are null after casting."""
    metric = ValueAnomalyZScore()
    df_nulls = pl.LazyFrame({"value": [None, None, None, None]})
    result = metric(df_nulls)

    # Null type column is not numeric
    assert result.details["is_anomaly"] is None
    assert result.details["z_score"] is None
    assert result.details["value"] is None
    assert "not numeric" in result.error


def test_value_anomaly_zscore_zero_stddev():
    """Test ValueAnomalyZScore when all values are identical (stddev=0)."""
    metric = ValueAnomalyZScore()
    df_constant = pl.LazyFrame({"value": [5.0, 5.0, 5.0, 5.0]})
    result = metric(df_constant)

    assert result.details["is_anomaly"] is False
    assert result.details["z_score"] == 0.0
    assert result.details["value"] == 5.0
    assert "std is zero" in result.details["reason"]


def test_value_anomaly_zscore_threshold_parsing():
    """Test that threshold is parsed correctly from metric name."""
    metric = ValueAnomalyZScore()

    # Test with custom threshold
    metric.name = "value_anomaly_zscore_threshold_3p5"
    threshold = metric._parse_threshold(metric.name)
    assert threshold == 3.5

    # Test with another custom threshold
    metric.name = "value_anomaly_zscore_threshold_1p25"
    threshold = metric._parse_threshold(metric.name)
    assert threshold == 1.25

    # Test with default (no threshold in name)
    metric.name = "value_anomaly_zscore"
    threshold = metric._parse_threshold(metric.name)
    assert threshold == 2.0

    # Test with invalid threshold
    metric.name = "value_anomaly_zscore_threshold_invalid"
    threshold = metric._parse_threshold(metric.name)
    assert threshold == 2.0  # Should default


def test_value_anomaly_zscore_with_exact_threshold():
    """Test ValueAnomalyZScore when z-score is computed."""
    metric = ValueAnomalyZScore()
    metric.name = "value_anomaly_zscore_threshold_1p5"

    # Create data where last value has z-score > 1.5
    # mean = 12.5, last = 20, std should make z-score > 1.5
    df = pl.LazyFrame({"value": [10.0, 10.0, 10.0, 20.0]})
    result = metric(df)

    assert result.details["z_score"] is not None
    assert result.details["threshold"] == 1.5


def test_value_anomaly_zscore_numeric_with_nulls():
    """Test ValueAnomalyZScore with numeric column containing nulls."""
    metric = ValueAnomalyZScore()
    df = pl.LazyFrame({"value": [5.0, None, 5.5, None, 5.2, 5.3, 10.0]})
    result = metric(df)

    # Should drop nulls and compute on valid values
    assert result.details["value"] == 10.0
    assert result.details["count"] == 5  # Non-null values
    assert result.details["is_anomaly"] is not None


def test_cross_run_stability_with_nulls_in_numeric():
    """Test CrossRunOutputStability with some nulls in numeric data."""
    metric = CrossRunOutputStability()
    df = pl.LazyFrame({"score": [7.0, None, 7.5, None, 7.2, 7.3, 9.5]})
    result = metric(df)

    assert result.details["count"] == 5  # Non-null values
    assert result.details["range"] is not None
    assert result.details["drift"] is not None


class TestEveryMetricInThisFileCanBeThresholded:
    """None of the three could be, for two different reasons.

    `cross_run_output_stability` returned `value=None` on every path with its
    numbers in `details`. `value_anomaly_zscore` and `volume_anomaly` returned
    a **bool**, and `_coerce_numeric_value` returned None for bools, so::

        volume_anomaly(expected_count=100) over 4 rows
          -> value True, the anomaly correctly detected
          -> thresholds {max: 0} -> no violation, exit 0

    A stability file where no stability check can fail a run.
    """

    DRIFTING = pl.LazyFrame({"v": [10.0, 11.0, 10.5, 99.0]})
    STABLE = pl.LazyFrame({"v": [10.0, 10.0, 10.0, 10.0]})

    def _violations(self, metric, value, rule_max=0):
        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        return check_thresholds(
            [{"metric": metric, "value": value}],
            {metric: ThresholdRule(max=rule_max)},
            {},
        )

    def test_cross_run_output_stability_reports_the_range(self):
        from heldtospec.metrics.stability_checks import CrossRunOutputStability

        result = CrossRunOutputStability()(self.DRIFTING)
        assert result.value == pytest.approx(89.0)
        assert result.value == result.details["range"]

    def test_a_drifting_column_trips_a_max_rule(self):
        from heldtospec.metrics.stability_checks import CrossRunOutputStability

        value = CrossRunOutputStability()(self.DRIFTING).value
        assert self._violations("cross_run_output_stability", value, rule_max=1.0)

    def test_a_stable_column_does_not(self):
        """The case that must stay quiet."""
        from heldtospec.metrics.stability_checks import CrossRunOutputStability

        result = CrossRunOutputStability()(self.STABLE)
        assert result.value == 0.0
        assert not self._violations("cross_run_output_stability", result.value, 1.0)

    def test_volume_anomaly_trips_a_max_rule(self):
        from heldtospec.metrics.stability_checks import volume_anomaly

        result = volume_anomaly(self.DRIFTING, expected_count=100)
        assert result.value is True
        assert self._violations("volume_anomaly", result.value)

    def test_a_healthy_volume_does_not(self):
        from heldtospec.metrics.stability_checks import volume_anomaly

        result = volume_anomaly(self.DRIFTING, expected_count=4)
        assert result.value is False
        assert not self._violations("volume_anomaly", result.value)

    def test_value_anomaly_zscore_trips_a_max_rule(self):
        from heldtospec.metrics.stability_checks import ValueAnomalyZScore

        result = ValueAnomalyZScore()(self.DRIFTING, threshold=0.5)
        assert result.value is True
        assert self._violations("value_anomaly_zscore", result.value)

    def test_a_value_within_the_cutoff_does_not(self):
        from heldtospec.metrics.stability_checks import ValueAnomalyZScore

        result = ValueAnomalyZScore()(self.DRIFTING, threshold=10.0)
        assert result.value is False
        assert not self._violations("value_anomaly_zscore", result.value)


class TestABooleanMetricValueIsThresholdable:
    """`_coerce_numeric_value` returned None for bools with no comment saying
    why, so every boolean metric's threshold was silently skipped. Finding 200
    gave that a warning; it should not have needed one."""

    def _coerce(self, value):
        from heldtospec.validation.thresholds import _coerce_numeric_value

        return _coerce_numeric_value(value)

    def test_true_is_one(self):
        assert self._coerce(True) == 1.0

    def test_false_is_zero(self):
        assert self._coerce(False) == 0.0

    def test_a_non_numeric_string_is_still_refused(self):
        """The guard that must stay: 'True' the string is not a number."""
        assert self._coerce("True") is None
        assert self._coerce("ERROR: boom") is None
        assert self._coerce(None) is None

    def test_a_real_number_is_unaffected(self):
        assert self._coerce(3) == 3.0
        assert self._coerce(2.5) == 2.5


class TestTheZScoreCutoffIsAParameter:
    """It was parsed out of the registered metric name - `..._threshold_3p5` -
    and the metric declared no parameters, so no config could reach it and it
    was always 2.0 in practice."""

    DRIFTING = pl.LazyFrame({"v": [10.0, 11.0, 10.5, 99.0]})

    def test_the_parameter_is_registered(self):
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        parameters = get_metric_metadata("value_anomaly_zscore").parameters
        assert parameters is not None
        assert "threshold" in parameters

    @pytest.mark.parametrize(
        ("threshold", "expected"),
        [(0.5, True), (1.0, True), (2.0, False), (10.0, False)],
    )
    def test_the_parameter_decides_the_verdict(self, threshold, expected):
        from heldtospec.metrics.stability_checks import ValueAnomalyZScore

        result = ValueAnomalyZScore()(self.DRIFTING, threshold=threshold)
        assert result.value is expected
        assert result.details["threshold"] == threshold

    def test_omitting_it_keeps_the_old_default(self):
        """Existing configs must not change behaviour."""
        from heldtospec.metrics.stability_checks import (
            DEFAULT_ZSCORE_THRESHOLD,
            ValueAnomalyZScore,
        )

        result = ValueAnomalyZScore()(self.DRIFTING)
        assert result.details["threshold"] == DEFAULT_ZSCORE_THRESHOLD == 2.0

    def test_the_name_encoded_form_still_works(self):
        """Anyone who registered a `..._threshold_Np0` subclass keeps working."""
        from heldtospec.metrics.stability_checks import ValueAnomalyZScore

        metric = ValueAnomalyZScore()
        metric.name = "value_anomaly_zscore_threshold_3p5"
        assert metric(self.DRIFTING).details["threshold"] == 3.5

    def test_the_parameter_wins_over_the_name(self):
        from heldtospec.metrics.stability_checks import ValueAnomalyZScore

        metric = ValueAnomalyZScore()
        metric.name = "value_anomaly_zscore_threshold_3p5"
        assert metric(self.DRIFTING, threshold=0.5).details["threshold"] == 0.5
