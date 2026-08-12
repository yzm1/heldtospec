"""Tests for the pearson_r metric used by the predictor_target_correlation scope."""

import polars as pl

from quivra.metrics.correlation import pearson_r


def _xy(x_cols: dict, y_vals: list, y_name: str = "target"):
    return pl.DataFrame(x_cols).lazy(), pl.Series(y_name, y_vals)


def test_perfect_positive_correlation():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [2.0, 4.0, 6.0, 8.0])
    result = pearson_r(X, y)
    assert result.error is None
    assert abs(result.value - 1.0) < 1e-9


def test_perfect_negative_correlation_keeps_sign_for_single_predictor():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [8.0, 6.0, 4.0, 2.0])
    result = pearson_r(X, y)
    assert abs(result.value + 1.0) < 1e-9, "single predictor should report signed r"


def test_multiple_predictors_report_strongest_magnitude():
    X, y = _xy(
        {"weak": [1.0, 5.0, 2.0, 9.0], "strong": [1.0, 2.0, 3.0, 4.0]},
        [2.0, 4.0, 6.0, 8.0],
    )
    result = pearson_r(X, y)
    assert result.details["strongest_predictor"] == "strong"
    assert result.value > 0.99
    assert set(result.details["correlations"]) == {"weak", "strong"}


def test_zero_variance_predictor_is_undefined_not_zero():
    X, y = _xy({"flat": [3.0, 3.0, 3.0, 3.0]}, [1.0, 2.0, 3.0, 4.0])
    result = pearson_r(X, y)
    # No usable correlation at all -> surfaced as an error, not a bogus 0.0
    assert result.value is None
    assert result.details["correlations"]["flat"] is None


def test_non_numeric_predictor_reported_as_none():
    X, y = _xy({"txt": ["a", "b", "c", "d"]}, [1.0, 2.0, 3.0, 4.0])
    result = pearson_r(X, y)
    assert result.details["correlations"]["txt"] is None


def test_length_mismatch_is_an_error():
    X = pl.DataFrame({"a": [1.0, 2.0, 3.0]}).lazy()
    y = pl.Series("target", [1.0, 2.0])
    result = pearson_r(X, y)
    assert result.value is None
    assert "does not match" in result.error


def test_too_few_rows_is_an_error():
    X, y = _xy({"a": [1.0]}, [2.0])
    result = pearson_r(X, y)
    assert result.value is None
    assert "2 rows" in result.error


def test_min_abs_correlation_gate_fails_weak_relationship():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [5.0, 3.0, 4.0, 3.2])
    result = pearson_r(X, y, min_abs_correlation=0.95)
    assert result.error is not None
    assert "min_abs_correlation" in result.details


def test_min_abs_correlation_gate_passes_strong_relationship():
    X, y = _xy({"a": [1.0, 2.0, 3.0, 4.0]}, [2.0, 4.0, 6.0, 8.0])
    result = pearson_r(X, y, min_abs_correlation=0.95)
    assert result.error is None


def test_registered_in_metric_registry():
    from quivra.metric_loader import discover_and_load_all_metrics
    from quivra.registry import get_metric_metadata

    discover_and_load_all_metrics()
    meta = get_metric_metadata("pearson_r")
    assert meta is not None
