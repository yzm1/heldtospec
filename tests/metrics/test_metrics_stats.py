import polars as pl
import pytest

from metrics.stats import ZeroVarianceCheck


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
