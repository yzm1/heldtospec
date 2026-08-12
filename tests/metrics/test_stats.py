import polars as pl
import pytest

from quivra.metrics.stats import (
    column_entropy,
    column_kurtosis,
    column_skewness,
    correlation_bounds,
    outlier_count,
    percentile_bounds,
)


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


# --- Entropy Tests ---


def test_column_entropy_uniform():
    """Uniform distribution has high entropy."""
    df = pl.LazyFrame({"x": ["a", "b", "c", "d"]})
    result = column_entropy(df)
    # log(4) = 1.386...
    assert result.value is not None
    assert result.value > 1.3


def test_column_entropy_all_same():
    """All same values has zero entropy."""
    df = pl.LazyFrame({"x": ["a", "a", "a", "a"]})
    result = column_entropy(df)
    assert result.value == 0.0


def test_column_entropy_normalized():
    """Normalized entropy should be in [0, 1]."""
    df = pl.LazyFrame({"x": ["a", "b", "c", "d"]})
    result = column_entropy(df, normalize=True)
    assert result.value is not None
    assert 0.99 <= result.value <= 1.0  # Uniform = max entropy = 1.0


def test_column_entropy_empty():
    """Empty/all-null column has zero entropy."""
    df = pl.LazyFrame({"x": pl.Series([], dtype=pl.Utf8)})
    result = column_entropy(df)
    assert result.value == 0.0


# --- Skewness Tests ---


def test_column_skewness_symmetric():
    """Symmetric distribution has skewness near zero."""
    df = pl.LazyFrame({"x": [1.0, 2.0, 3.0, 4.0, 5.0]})
    result = column_skewness(df)
    assert result.value is not None
    assert abs(result.value) < 0.01


def test_column_skewness_right_skewed():
    """Right-skewed distribution has positive skewness."""
    df = pl.LazyFrame({"x": [1.0, 1.0, 1.0, 1.0, 10.0]})
    result = column_skewness(df)
    assert result.value is not None
    assert result.value > 1.0  # Positively skewed


def test_column_skewness_left_skewed():
    """Left-skewed distribution has negative skewness."""
    df = pl.LazyFrame({"x": [10.0, 10.0, 10.0, 10.0, 1.0]})
    result = column_skewness(df)
    assert result.value is not None
    assert result.value < -1.0  # Negatively skewed


def test_column_skewness_non_numeric():
    """Non-numeric column returns error."""
    df = pl.LazyFrame({"x": ["a", "b", "c"]})
    result = column_skewness(df)
    assert result.value is None
    assert result.error is not None


# --- Kurtosis Tests ---


def test_column_kurtosis_uniform():
    """Uniform distribution has negative excess kurtosis."""
    df = pl.LazyFrame({"x": list(range(100))})
    result = column_kurtosis(df)
    assert result.value is not None
    # Uniform has kurtosis ~ -1.2
    assert result.value < 0


def test_column_kurtosis_peaky():
    """Distribution with heavy center has positive kurtosis."""
    # Create a leptokurtic distribution (heavy tails + peak)
    import random

    random.seed(42)
    values = [0.0] * 100 + [10.0, -10.0]  # Mostly center with outliers
    df = pl.LazyFrame({"x": values})
    result = column_kurtosis(df)
    assert result.value is not None
    assert result.value > 0  # Positive excess kurtosis


def test_column_kurtosis_pearsons():
    """Test Pearson's kurtosis (normal = 3)."""
    df = pl.LazyFrame({"x": list(range(100))})
    result = column_kurtosis(df, excess=False)
    assert result.value is not None
    # Pearson's = excess + 3
    assert result.value > 1.5  # Should be around 1.8 (excess -1.2 + 3)


def test_column_kurtosis_non_numeric():
    """Non-numeric column returns error."""
    df = pl.LazyFrame({"x": ["a", "b", "c"]})
    result = column_kurtosis(df)
    assert result.value is None
    assert result.error is not None
