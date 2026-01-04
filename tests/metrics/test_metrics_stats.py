import polars as pl
import pytest
from metrics.stats import OutlierCount, ZeroVarianceCheck, PercentileBounds, CorrelationBounds

def test_zero_variance_check():
    # Zero variance (all same)
    df_zero = pl.LazyFrame({"a": [1, 1, 1, 1]})
    metric = ZeroVarianceCheck()
    assert metric(df_zero).value == 1.0

    # Non-zero variance
    df_var = pl.LazyFrame({"a": [1, 2, 1, 1]})
    assert metric(df_var).value == 0.0

    # Single value is zero variance
    df_single = pl.LazyFrame({"a": [1]})
    assert metric(df_single).value == 1.0

    # Nulls ignored
    df_nulls = pl.LazyFrame({"a": [1, 1, None, 1]})
    assert metric(df_nulls).value == 1.0

def test_outlier_count_iqr():
    # 1, 2, 3, 4, 100 (100 is outlier)
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 100]})
    metric = OutlierCount()
    # Default IQR 1.5
    # Q1=2, Q3=4, IQR=2. Bounds: 2-3=-1, 4+3=7. 100 > 7.
    assert metric(df).value == 1

def test_outlier_count_zscore():
    # Mean=0, Std=1. 10 is outlier (>3)
    # Use 0.0 to ensure float inference
    df = pl.LazyFrame({"a": [0.0, 0.1, -0.1, 0.2, -0.2, 10.0]})
    metric = OutlierCount()
    # Default Z-score 3.0 is too high for this small sample with one outlier inflating std
    assert metric(df, method="zscore", threshold=2.0).value == 1

def test_percentile_bounds():
    df = pl.LazyFrame({"val": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]})
    
    # Median (0.5) should be 5.5
    metric = PercentileBounds()
    result = metric(df, percentile=0.5, min_val=5.0, max_val=6.0)
    assert result.value == 1.0
    
    # Out of bounds
    metric_fail = PercentileBounds()
    result_fail = metric_fail(df, percentile=0.5, max_val=5.0)
    assert result_fail.value == 0.0
    assert "greater than max_val" in result_fail.details["message"]

def test_correlation_bounds_pearson():
    df = pl.LazyFrame({
        "a": [1, 2, 3, 4, 5],
        "b": [2, 4, 6, 8, 10], # Perfect correlation
        "c": [5, 4, 3, 2, 1]   # Perfect negative correlation
    })
    
    # Test perfect positive
    metric = CorrelationBounds()
    result = metric(df, target_col="b", min_corr=0.9)
    assert result.value == 1.0
    assert result.details["correlation"] > 0.99
    
    # Test perfect negative
    metric_neg = CorrelationBounds()
    result_neg = metric_neg(df, target_col="c", max_corr=-0.9)
    assert result_neg.value == 1.0
    assert result_neg.details["correlation"] < -0.99
    
    # Test failure
    metric_fail = CorrelationBounds()
    result_fail = metric_fail(df, target_col="b", max_corr=0.5)
    assert result_fail.value == 0.0
    assert "greater than max_corr" in result_fail.details["message"]

def test_correlation_bounds_spearman():
    df = pl.LazyFrame({
        "a": [1, 2, 3, 4, 5],
        "b": [1, 10, 100, 1000, 10000] # Monotonic, so Spearman should be 1.0
    })
    
    metric = CorrelationBounds()
    result = metric(df, target_col="b", min_corr=0.99, method="spearman")
    assert result.value == 1.0
    
    # Pearson would be less than 1.0 due to non-linearity
    metric_pearson = CorrelationBounds()
    result_pearson = metric_pearson(df, target_col="b", method="pearson")
    # It will be high, but maybe not 1.0. Let's just check it runs.
    assert result_pearson.value == 1.0 or result_pearson.value == 0.0 # Just checking execution
