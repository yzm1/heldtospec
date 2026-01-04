import polars as pl
import pytest

from metrics.stats import correlation_bounds, outlier_count, percentile_bounds


def test_outlier_count_iqr():
    # 1, 2, 3, 4, 5, 100
    # Q1=2, Q3=5 (approx). IQR=3.
    # Upper = 5 + 1.5*3 = 9.5.
    # 100 is outlier.
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5, 100]})
    result = outlier_count(df, method="iqr", threshold=1.5)
    assert result.value == 1


def test_outlier_count_zscore():
    # Mean=0, Std=1.
    # 10 is outlier (> 3).
    df = pl.LazyFrame({"a": [0.0, 0.1, -0.1, 0.2, -0.2, 10.0]})
    result = outlier_count(df, method="zscore", threshold=2.0)
    assert result.value == 1


def test_percentile_bounds():
    df = pl.LazyFrame({"a": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]})
    # P90 is 9 or 10 depending on interpolation.
    # Let's say P50 is 5.5.

    # Check P50 is between 4 and 6
    result = percentile_bounds(df, percentile=0.5, min_value=4, max_value=6)
    assert result.value == 1.0

    # Check P50 is > 10 (Fail)
    result = percentile_bounds(df, percentile=0.5, min_value=10)
    assert result.value == 0.0


def test_correlation_bounds():
    df = pl.LazyFrame(
        {
            "a": [1, 2, 3, 4, 5],
            "b": [2, 4, 6, 8, 10],  # Perfect correlation 1.0
        }
    )

    result = correlation_bounds(df, min_correlation=0.9)
    assert result.value == 1.0

    result = correlation_bounds(df, max_correlation=0.5)
    assert result.value == 0.0

    df_neg = pl.LazyFrame(
        {
            "a": [1, 2, 3],
            "b": [3, 2, 1],  # -1.0
        }
    )
    result = correlation_bounds(df_neg, min_correlation=0.0)
    assert result.value == 0.0
