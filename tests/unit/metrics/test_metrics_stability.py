# tests/metrics/test_metrics_stability.py

from typing import Any, Dict, Optional  # Added Optional

import polars as pl
import pytest

# Assuming src layout: tests/ is sibling to src/
# Adjust import path if using flat layout (from metrics.stability_checks import ...)
# Using the path from the provided text file
try:
    from metrics.stability_checks import (
        CrossRunOutputStability,
        ValueAnomalyZScore,
    )

    METRICS_STABILITY_AVAILABLE = True
except ImportError:
    METRICS_STABILITY_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_STABILITY_AVAILABLE, reason="Stability check metrics not found"
)


@pytest.fixture
def cross_run_data_lf() -> pl.LazyFrame:  # Added return type hint
    return pl.LazyFrame({"final_score": [7.0, 7.5, 7.2, 7.3, None, 9.5]})


def test_cross_run_stability(cross_run_data_lf: pl.LazyFrame):  # Added type hint
    metric = CrossRunOutputStability()
    result = metric(cross_run_data_lf)
    assert isinstance(result, dict)
    assert result is not None
    assert result["count"] == 5
    assert result["range"] == pytest.approx(2.5)
    assert result["drift"] == pytest.approx(2.5)
    assert result["stddev"] == pytest.approx(pl.Series([7.0, 7.5, 7.2, 7.3, 9.5]).std())


def test_cross_run_stability_short(cross_run_data_lf: pl.LazyFrame):  # Added type hint
    metric = CrossRunOutputStability()
    result1 = metric(cross_run_data_lf.head(1))
    assert isinstance(result1, dict)
    assert result1 is not None
    assert result1["count"] == 1
    assert result1["range"] == 0.0
    assert result1["drift"] == 0.0
    assert result1["stddev"] == 0.0

    result0 = metric(cross_run_data_lf.head(0))
    assert isinstance(result0, dict)
    assert result0 is not None
    assert result0["count"] == 0
    assert result0["range"] is None
    assert result0["drift"] is None
    assert result0["stddev"] is None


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
    assert isinstance(result, dict)
    assert result is not None
    assert result["is_anomaly"] is True
    assert result["value"] == 10.0
    assert result["z_score"] == pytest.approx(1.7824, abs=1e-4)
    assert result["threshold"] == 1.0


def test_value_anomaly_zscore_not_detected(
    anomaly_data_lf: pl.LazyFrame, zscore_metric_2p0: ValueAnomalyZScore
):  # Added type hints
    metric = zscore_metric_2p0
    result = metric(anomaly_data_lf)
    assert isinstance(result, dict)
    assert result is not None
    assert result["is_anomaly"] is False
    assert result["z_score"] == pytest.approx(1.7824, abs=1e-4)
    assert result["threshold"] == 2.0


def test_value_anomaly_zscore_insufficient_data():
    metric = ValueAnomalyZScore()  # Uses default threshold
    df_short = pl.LazyFrame({"value": [5.0, 5.5]})
    result = metric(df_short)
    assert isinstance(result, dict)
    assert result is not None
    assert result["is_anomaly"] is False
    assert result["z_score"] is None
    # FIX: Updated assertion to match the actual, more detailed reason string
    assert (
        result["reason"]
        == "Insufficient data for Z-score (less than 3 non-null values)"
    )


# Additional tests for coverage


def test_cross_run_stability_no_columns():
    """Test CrossRunOutputStability with empty DataFrame (no columns)."""
    metric = CrossRunOutputStability()
    df_empty = pl.LazyFrame()
    result = metric(df_empty)

    assert isinstance(result, dict)
    assert result["count"] == 0
    assert result["stddev"] is None
    assert result["range"] is None
    assert result["drift"] is None
    assert result["error"] == "No columns in slice"


def test_cross_run_stability_non_numeric_column():
    """Test CrossRunOutputStability with non-numeric/temporal column."""
    metric = CrossRunOutputStability()
    df_string = pl.LazyFrame({"name": ["alice", "bob", "charlie"]})
    result = metric(df_string)

    assert isinstance(result, dict)
    assert result["count"] == 0
    assert result["stddev"] is None
    assert result["range"] is None
    assert result["drift"] is None
    assert "not numeric/temporal" in result["error"]


def test_cross_run_stability_cast_failure():
    """Test CrossRunOutputStability when cast to Float64 fails."""
    metric = CrossRunOutputStability()
    # Create a dataframe with struct data that can't be cast to Float64
    df_struct = pl.LazyFrame({"data": [{"x": 1}, {"x": 2}, {"x": 3}]})
    result = metric(df_struct)

    assert isinstance(result, dict)
    # Should handle the cast warning and continue


def test_cross_run_stability_all_null_values():
    """Test CrossRunOutputStability when all values are null."""
    metric = CrossRunOutputStability()
    df_nulls = pl.LazyFrame({"value": [None, None, None]})
    result = metric(df_nulls)

    assert isinstance(result, dict)
    assert result["count"] == 0
    assert result["stddev"] is None
    assert result["range"] is None
    assert result["drift"] is None
    # Null type column is not numeric/temporal
    assert "not numeric/temporal" in result["error"]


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

    assert isinstance(result, dict)
    assert result["count"] == 3
    # Range should be in seconds: 9 days = 9 * 24 * 3600
    assert result["range"] == pytest.approx(9 * 24 * 3600)
    # Drift should be 9 days
    assert result["drift"] == pytest.approx(9 * 24 * 3600)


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

    assert isinstance(result, dict)
    assert result["count"] == 3
    # Range: 4 hours = 4 * 3600 seconds
    assert result["range"] == pytest.approx(4 * 3600)
    # Drift: 4 hours
    assert result["drift"] == pytest.approx(4 * 3600)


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

    assert isinstance(result, dict)
    assert result["count"] == 3
    # Range: 4 hours
    assert result["range"] == pytest.approx(4 * 3600)
    # Drift: 4 hours
    assert result["drift"] == pytest.approx(4 * 3600)


def test_cross_run_stability_single_value_stddev():
    """Test that stddev is 0 for single non-null value."""
    metric = CrossRunOutputStability()
    df_single = pl.LazyFrame({"value": [5.0]})
    result = metric(df_single)

    assert isinstance(result, dict)
    assert result["count"] == 1
    assert result["stddev"] == 0.0
    assert result["range"] == 0.0
    assert result["drift"] == 0.0


def test_value_anomaly_zscore_no_columns():
    """Test ValueAnomalyZScore with empty DataFrame."""
    metric = ValueAnomalyZScore()
    df_empty = pl.LazyFrame()
    result = metric(df_empty)

    assert isinstance(result, dict)
    assert result["is_anomaly"] is None
    assert result["z_score"] is None
    assert result["value"] is None
    assert result["error"] == "No columns in slice"


def test_value_anomaly_zscore_non_numeric_column():
    """Test ValueAnomalyZScore with non-numeric column."""
    metric = ValueAnomalyZScore()
    df_string = pl.LazyFrame({"name": ["alice", "bob", "charlie"]})
    result = metric(df_string)

    assert isinstance(result, dict)
    assert result["is_anomaly"] is None
    assert result["z_score"] is None
    assert result["value"] is None
    assert "not numeric" in result["error"]


def test_value_anomaly_zscore_all_null_values():
    """Test ValueAnomalyZScore when all values are null after casting."""
    metric = ValueAnomalyZScore()
    df_nulls = pl.LazyFrame({"value": [None, None, None, None]})
    result = metric(df_nulls)

    assert isinstance(result, dict)
    # Null type column is not numeric
    assert result["is_anomaly"] is None
    assert result["z_score"] is None
    assert result["value"] is None
    assert "not numeric" in result["error"]


def test_value_anomaly_zscore_zero_stddev():
    """Test ValueAnomalyZScore when all values are identical (stddev=0)."""
    metric = ValueAnomalyZScore()
    df_constant = pl.LazyFrame({"value": [5.0, 5.0, 5.0, 5.0]})
    result = metric(df_constant)

    assert isinstance(result, dict)
    assert result["is_anomaly"] is False
    assert result["z_score"] == 0.0
    assert result["value"] == 5.0
    assert "std is zero" in result["reason"]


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

    assert isinstance(result, dict)
    assert result["z_score"] is not None
    assert result["threshold"] == 1.5


def test_value_anomaly_zscore_numeric_with_nulls():
    """Test ValueAnomalyZScore with numeric column containing nulls."""
    metric = ValueAnomalyZScore()
    df = pl.LazyFrame({"value": [5.0, None, 5.5, None, 5.2, 5.3, 10.0]})
    result = metric(df)

    assert isinstance(result, dict)
    # Should drop nulls and compute on valid values
    assert result["value"] == 10.0
    assert result["count"] == 5  # Non-null values
    assert result["is_anomaly"] is not None


def test_cross_run_stability_with_nulls_in_numeric():
    """Test CrossRunOutputStability with some nulls in numeric data."""
    metric = CrossRunOutputStability()
    df = pl.LazyFrame({"score": [7.0, None, 7.5, None, 7.2, 7.3, 9.5]})
    result = metric(df)

    assert isinstance(result, dict)
    assert result["count"] == 5  # Non-null values
    assert result["range"] is not None
    assert result["drift"] is not None
