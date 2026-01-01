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
