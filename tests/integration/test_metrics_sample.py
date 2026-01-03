# tests/metrics/test_metrics_stability.py


import polars as pl
import pytest

from quivra.metric_result import MetricResult

try:
    from metrics.stability_checks import CrossRunOutputStability, ValueAnomalyZScore

    METRICS_STABILITY_AVAILABLE = True
except ImportError:
    METRICS_STABILITY_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_STABILITY_AVAILABLE, reason="Stability check metrics not found"
)


@pytest.fixture
def cross_run_data_lf():
    return pl.LazyFrame({"final_score": [7.0, 7.5, 7.2, 7.3, None, 9.5]})


def test_cross_run_stability(cross_run_data_lf):
    metric = CrossRunOutputStability()
    result = metric(cross_run_data_lf)
    assert isinstance(result, MetricResult)
    assert result.details["count"] == 5
    assert result.details["range"] == pytest.approx(2.5)
    assert result.details["drift"] == pytest.approx(2.5)
    assert result.details["stddev"] == pytest.approx(
        pl.Series([7.0, 7.5, 7.2, 7.3, 9.5]).std()
    )


def test_cross_run_stability_short(cross_run_data_lf):
    metric = CrossRunOutputStability()
    result1 = metric(cross_run_data_lf.head(1))
    assert isinstance(result1, MetricResult)
    assert result1.details["count"] == 1
    assert result1.details["range"] == 0.0
    assert result1.details["drift"] == 0.0
    assert result1.details["stddev"] == 0.0

    result0 = metric(cross_run_data_lf.head(0))
    assert isinstance(result0, MetricResult)
    assert result0.details["count"] == 0
    assert result0.details["range"] is None
    assert result0.details["drift"] is None
    assert result0.details["stddev"] is None


@pytest.fixture
def zscore_metric_2p0():
    metric = ValueAnomalyZScore()
    metric.name = "value_anomaly_zscore_threshold_2p0"
    return metric


@pytest.fixture
def zscore_metric_1p0():
    metric = ValueAnomalyZScore()
    metric.name = "value_anomaly_zscore_threshold_1p0"
    return metric


@pytest.fixture
def anomaly_data_lf():
    return pl.LazyFrame({"value": [5.0, 5.5, 5.2, 5.3, 10.0]})


def test_value_anomaly_zscore_detected(anomaly_data_lf, zscore_metric_1p0):
    metric = zscore_metric_1p0
    result = metric(anomaly_data_lf)
    assert isinstance(result, MetricResult)
    assert result.details["is_anomaly"] is True
    assert result.details["value"] == 10.0
    assert result.details["z_score"] == pytest.approx(1.7824, abs=1e-4)
    assert result.details["threshold"] == 1.0


def test_value_anomaly_zscore_not_detected(anomaly_data_lf, zscore_metric_2p0):
    metric = zscore_metric_2p0
    result = metric(anomaly_data_lf)
    assert isinstance(result, MetricResult)
    assert result.details["is_anomaly"] is False
    assert result.details["z_score"] == pytest.approx(1.7824, abs=1e-4)
    assert result.details["threshold"] == 2.0


def test_value_anomaly_zscore_insufficient_data():
    metric = ValueAnomalyZScore()  # Uses default threshold
    df_short = pl.LazyFrame({"value": [5.0, 5.5]})
    result = metric(df_short)
    assert isinstance(result, MetricResult)
    assert result.details["is_anomaly"] is False
    assert result.details["z_score"] is None
    # FIX: Corrected assertion for the reason string
    assert (
        result.details["reason"]
        == "Insufficient data for Z-score (less than 3 non-null values)"
    )
