import polars as pl
import pytest

from heldtospec.metrics.validity_checks import numeric_precision


def test_numeric_precision_basic():
    df = pl.LazyFrame({"val": [1.23, 1.2, 1.0, 1.234, 1.2345]})

    # decimals=2
    # 1.23 -> ok
    # 1.2 -> ok (1.20)
    # 1.0 -> ok (1.00)
    # 1.234 -> fail
    # 1.2345 -> fail
    # 3/5 = 60.0%

    result = numeric_precision(df, decimals=2)
    assert result.value == 60.0


def test_numeric_precision_integers():
    df = pl.LazyFrame({"val": [1, 2, 3, 4, 5]})
    # Integers always have 0 decimals, so they satisfy any decimals >= 0
    result = numeric_precision(df, decimals=2)
    assert result.value == 100.0

    result = numeric_precision(df, decimals=0)
    assert result.value == 100.0


def test_numeric_precision_mixed():
    df = pl.LazyFrame({"val": [1.1, 1.11, 1.111, None]})
    # decimals=1
    # 1.1 -> ok
    # 1.11 -> fail
    # 1.111 -> fail
    # None -> ignored
    # 1/3 = 33.333...

    result = numeric_precision(df, decimals=1)
    assert result.value == pytest.approx(33.333333)


def test_numeric_precision_non_numeric():
    df = pl.LazyFrame({"val": ["a", "b", "c"]})
    result = numeric_precision(df, decimals=2)
    assert result.value is None


def test_numeric_precision_empty():
    """ASSERTED THE DEFECT: 100.0 for an empty column claimed every value
    respects the precision limit when there are no values, and passed a
    `min: 100` gate on nothing. A percentage over an empty denominator is
    undefined; a *count* metric may honestly return 0 for the same input, and
    value_range does."""
    df = pl.LazyFrame({"val": []}, schema={"val": pl.Float64})
    result = numeric_precision(df, decimals=2)
    assert result.value is None
    assert result.error
