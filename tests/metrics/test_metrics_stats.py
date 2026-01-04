import polars as pl
import pytest

from metrics.stats import OutlierCount, ZeroVarianceCheck


def test_zero_variance_check():
    metric = ZeroVarianceCheck()

    # Case 1: Single value (zero variance)
    df1 = pl.LazyFrame({"a": [1, 1, 1]})
    assert metric(df1).value == 1.0

    # Case 2: Multiple values (non-zero variance)
    df2 = pl.LazyFrame({"a": [1, 2, 1]})
    assert metric(df2).value == 0.0

    # Case 3: Single value with nulls
    df3 = pl.LazyFrame({"a": [1, None, 1]})
    assert metric(df3).value == 1.0

    # Case 4: All nulls (n_unique = 0)
    df4 = pl.LazyFrame({"a": [None, None]})
    assert metric(df4).value == 0.0

    # Case 5: Empty
    df5 = pl.LazyFrame({"a": []}, schema={"a": pl.Int64})
    assert metric(df5).value == 0.0

def test_outlier_count_iqr():
    metric = OutlierCount(method="iqr", threshold=1.5)

    # Data: 1, 2, 3, 4, 5, 100
    # Q1 = 2, Q3 = 5 (approx)
    # IQR = 3
    # Upper = 5 + 1.5*3 = 9.5
    # 100 is outlier

    df = pl.LazyFrame({"val": [1, 2, 3, 4, 5, 100]})
    assert metric(df).value == 1

    # No outliers
    df2 = pl.LazyFrame({"val": [1, 2, 3, 4, 5]})
    assert metric(df2).value == 0


def test_outlier_count_zscore():
    metric = OutlierCount(method="zscore", threshold=2.0)

    # Let's use many points to stabilize mean/std
    data = [0] * 100 + [100]
    df = pl.LazyFrame({"val": data})
    # Mean ~ 1
    # Std ~ 10
    # 100 - 1 = 99. 99 / 10 = 9.9. Outlier!

    assert metric(df).value == 1
