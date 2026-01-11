# tests/metrics/test_metrics_basic_stats.py
import os
import sys

import polars as pl
import pytest

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from metrics.basic_stats import (
    ColumnLengthStats,
    ColumnMax,
    ColumnMean,
    ColumnMedian,
    ColumnMin,
    ColumnNullPercentage,
    ColumnPercentile,
    ColumnStddev,
    ColumnUniquenessPercentage,
    DataExistsInSlice,
    RowCount,
)


@pytest.fixture
def empty_lf():
    return pl.LazyFrame()


@pytest.fixture
def basic_lf():
    return pl.LazyFrame(
        {"col_a": [1, 2, 3, 2, None], "col_b": ["x", "y", "z", "y", "x"]}
    )


@pytest.fixture
def all_null_lf():
    return pl.LazyFrame({"col_n": [None, None, None]})


def test_data_exists_in_slice(basic_lf, empty_lf, all_null_lf):
    metric = DataExistsInSlice()
    assert metric(basic_lf).value == 1
    assert metric(empty_lf).value == 0
    assert metric(all_null_lf).value == 1


def test_row_count(basic_lf, empty_lf, all_null_lf):
    metric = RowCount()
    assert metric(basic_lf).value == 5
    assert metric(empty_lf).value == 0
    assert metric(all_null_lf).value == 3


def test_column_null_percentage(basic_lf, empty_lf, all_null_lf):
    metric = ColumnNullPercentage()
    assert metric(basic_lf.select("col_a")).value == pytest.approx(20.0)
    assert metric(basic_lf.select("col_b")).value == pytest.approx(0.0)
    assert metric(all_null_lf.select("col_n")).value == pytest.approx(100.0)
    # FIXED: Metric was returning None, now should return 0.0 for empty input
    assert metric(empty_lf).value == pytest.approx(0.0)


def test_column_uniqueness_percentage(basic_lf, empty_lf, all_null_lf):
    metric = ColumnUniquenessPercentage()
    assert metric(basic_lf.select("col_a")).value == pytest.approx(75.0)
    assert metric(basic_lf.select("col_b")).value == pytest.approx(60.0)
    assert metric(all_null_lf.select("col_n")).value == pytest.approx(100.0)
    assert metric(empty_lf).value == pytest.approx(100.0)


def test_column_mean(basic_lf, empty_lf, all_null_lf):
    metric = ColumnMean()
    assert metric(basic_lf.select("col_a")).value == pytest.approx(2.0)
    assert metric(basic_lf.select("col_b")).value is None
    assert metric(all_null_lf.select("col_n")).value is None
    assert metric(empty_lf).value is None


def test_column_stddev(basic_lf, empty_lf, all_null_lf):
    """Test standard deviation calculation."""
    metric = ColumnStddev()
    # col_a = [1, 2, 3, 2, None] -> non-null: [1, 2, 3, 2]
    # mean = 2.0, variance = ((1-2)^2 + (2-2)^2 + (3-2)^2 + (2-2)^2)/4 = 2/4 = 0.5
    # However, Polars uses sample std (ddof=1 by default), so:
    # variance = ((1-2)^2 + (2-2)^2 + (3-2)^2 + (2-2)^2)/3 = 2/3
    # std = sqrt(2/3) ≈ 0.8165
    assert metric(basic_lf.select("col_a")).value == pytest.approx(0.8165, abs=0.001)
    assert metric(basic_lf.select("col_b")).value is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")).value is None
    assert metric(empty_lf).value is None


def test_column_min(basic_lf, empty_lf, all_null_lf):
    """Test minimum value calculation."""
    metric = ColumnMin()
    # col_a = [1, 2, 3, 2, None] -> min = 1
    assert metric(basic_lf.select("col_a")).value == pytest.approx(1.0)
    assert metric(basic_lf.select("col_b")).value is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")).value is None
    assert metric(empty_lf).value is None


def test_column_max(basic_lf, empty_lf, all_null_lf):
    """Test maximum value calculation."""
    metric = ColumnMax()
    # col_a = [1, 2, 3, 2, None] -> max = 3
    assert metric(basic_lf.select("col_a")).value == pytest.approx(3.0)
    assert metric(basic_lf.select("col_b")).value is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")).value is None
    assert metric(empty_lf).value is None


def test_column_median(basic_lf, empty_lf, all_null_lf):
    """Test median value calculation."""
    metric = ColumnMedian()
    # col_a = [1, 2, 3, 2, None] -> non-null sorted: [1, 2, 2, 3] -> median = 2
    assert metric(basic_lf.select("col_a")).value == pytest.approx(2.0)
    assert metric(basic_lf.select("col_b")).value is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")).value is None
    assert metric(empty_lf).value is None


def test_column_min_max_edge_cases():
    """Test min/max with edge cases like single value, negative numbers."""
    single_value_lf = pl.LazyFrame({"val": [42.0]})
    negative_lf = pl.LazyFrame({"val": [-10, -5, -20, 0, 5]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    # Single value
    assert min_metric(single_value_lf).value == pytest.approx(42.0)
    assert max_metric(single_value_lf).value == pytest.approx(42.0)

    # Negative numbers
    assert min_metric(negative_lf).value == pytest.approx(-20.0)
    assert max_metric(negative_lf).value == pytest.approx(5.0)


def test_column_median_even_odd_counts():
    """Test median with even and odd number of values."""
    odd_count_lf = pl.LazyFrame({"val": [1, 2, 3]})
    even_count_lf = pl.LazyFrame({"val": [1, 2, 3, 4]})

    metric = ColumnMedian()

    # Odd count: median is middle value (2)
    assert metric(odd_count_lf).value == pytest.approx(2.0)

    # Even count: median is average of two middle values (2.5)
    assert metric(even_count_lf).value == pytest.approx(2.5)


def test_column_min_all_nulls():
    """Test ColumnMin with all null values."""
    all_null_numeric = pl.LazyFrame(
        {"val": [None, None, None]}, schema={"val": pl.Float64}
    )
    metric = ColumnMin()
    assert metric(all_null_numeric).value is None


def test_column_max_all_nulls():
    """Test ColumnMax with all null values."""
    all_null_numeric = pl.LazyFrame(
        {"val": [None, None, None]}, schema={"val": pl.Float64}
    )
    metric = ColumnMax()
    assert metric(all_null_numeric).value is None


def test_column_min_empty_dataframe():
    """Test ColumnMin with empty DataFrame."""
    empty_with_schema = pl.LazyFrame(schema={"val": pl.Float64})
    metric = ColumnMin()
    assert metric(empty_with_schema).value is None

    # Empty with no schema
    completely_empty = pl.LazyFrame()
    assert metric(completely_empty).value is None


def test_column_max_empty_dataframe():
    """Test ColumnMax with empty DataFrame."""
    empty_with_schema = pl.LazyFrame(schema={"val": pl.Float64})
    metric = ColumnMax()
    assert metric(empty_with_schema).value is None

    # Empty with no schema
    completely_empty = pl.LazyFrame()
    assert metric(completely_empty).value is None


def test_column_min_single_null():
    """Test ColumnMin with single null value."""
    single_null = pl.LazyFrame({"val": [None]}, schema={"val": pl.Float64})
    metric = ColumnMin()
    assert metric(single_null).value is None


def test_column_max_single_null():
    """Test ColumnMax with single null value."""
    single_null = pl.LazyFrame({"val": [None]}, schema={"val": pl.Float64})
    metric = ColumnMax()
    assert metric(single_null).value is None


def test_column_min_max_with_zeros():
    """Test ColumnMin and ColumnMax with zero values."""
    with_zeros = pl.LazyFrame({"val": [0.0, 0.0, 0.0]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    assert min_metric(with_zeros).value == pytest.approx(0.0)
    assert max_metric(with_zeros).value == pytest.approx(0.0)


def test_column_min_max_with_floats():
    """Test ColumnMin and ColumnMax with floating point precision."""
    float_data = pl.LazyFrame({"val": [1.23456789, 9.87654321, 5.5, None]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    assert min_metric(float_data).value == pytest.approx(1.23456789)
    assert max_metric(float_data).value == pytest.approx(9.87654321)


def test_column_min_max_with_integers():
    """Test ColumnMin and ColumnMax with integer data."""
    int_data = pl.LazyFrame({"val": [10, 20, 30, None, 5]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    assert min_metric(int_data).value == pytest.approx(5.0)
    assert max_metric(int_data).value == pytest.approx(30.0)


def test_column_min_max_extreme_values():
    """Test ColumnMin and ColumnMax with extreme values."""
    extreme_data = pl.LazyFrame({"val": [-1e308, 1e308, 0.0]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    assert min_metric(extreme_data).value == pytest.approx(-1e308)
    assert max_metric(extreme_data).value == pytest.approx(1e308)


def test_column_min_max_non_numeric():
    """Test ColumnMin and ColumnMax with non-numeric columns."""
    string_data = pl.LazyFrame({"val": ["a", "b", "c"]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    # Should return None for non-numeric data
    assert min_metric(string_data).value is None
    assert max_metric(string_data).value is None


def test_column_min_max_mixed_nulls():
    """Test ColumnMin and ColumnMax with mixed nulls and values."""
    mixed_data = pl.LazyFrame({"val": [None, 10.0, None, 5.0, None, 15.0, None]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    # Should ignore nulls
    assert min_metric(mixed_data).value == pytest.approx(5.0)
    assert max_metric(mixed_data).value == pytest.approx(15.0)


def test_column_min_max_duplicate_extremes():
    """Test ColumnMin and ColumnMax when min/max values appear multiple times."""
    duplicate_extremes = pl.LazyFrame({"val": [1, 1, 5, 10, 10, 10, 5, 1]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    assert min_metric(duplicate_extremes).value == pytest.approx(1.0)
    assert max_metric(duplicate_extremes).value == pytest.approx(10.0)


def test_column_percentile_basic():
    lf = pl.LazyFrame({"val": [1, 2, 3, 4, 5]})

    assert ColumnPercentile()(lf.select("val"), p=0).value == pytest.approx(1.0)
    assert ColumnPercentile()(lf.select("val"), p=50).value == pytest.approx(3.0)
    assert ColumnPercentile()(lf.select("val"), p=100).value == pytest.approx(5.0)


def test_column_percentile_invalid_p_raises():
    lf = pl.LazyFrame({"val": [1, 2, 3]})
    with pytest.raises(ValueError, match=r"p must be in \[0, 100\]"):
        ColumnPercentile()(lf.select("val"), p=-1)
    with pytest.raises(ValueError, match=r"p must be in \[0, 100\]"):
        ColumnPercentile()(lf.select("val"), p=101)


def test_column_percentile_non_numeric_and_empty():
    assert (
        ColumnPercentile()(pl.LazyFrame({"s": ["a", "b"]}).select("s"), p=50).value
        is None
    )
    assert (
        ColumnPercentile()(pl.LazyFrame(schema={"val": pl.Float64}), p=50).value is None
    )


def test_column_length_stats_basic():
    """Test string length statistics with normal text data."""
    metric = ColumnLengthStats()
    lf = pl.LazyFrame({"text": ["a", "bb", "ccc", "dddd"]})

    result = metric(lf.select("text"))

    assert result.value == pytest.approx(2.5)  # avg: (1+2+3+4)/4 = 2.5
    assert result.details["min"] == 1
    assert result.details["max"] == 4
    assert result.details["avg"] == pytest.approx(2.5)
    assert result.details["count"] == 4


def test_column_length_stats_with_nulls():
    """Test string length statistics ignoring null values."""
    metric = ColumnLengthStats()
    lf = pl.LazyFrame({"text": ["hello", None, "world", None, "!"]})

    result = metric(lf.select("text"))

    # Only non-null values: "hello" (5), "world" (5), "!" (1)
    # avg: (5+5+1)/3 = 3.67
    assert result.value == pytest.approx(3.67, abs=0.01)
    assert result.details["min"] == 1
    assert result.details["max"] == 5
    assert result.details["count"] == 3


def test_column_length_stats_all_nulls():
    """Test string length statistics with all null values."""
    metric = ColumnLengthStats()
    lf = pl.LazyFrame({"text": [None, None, None]})

    result = metric(lf.select("text"))

    assert result.value is None
    assert result.details["min"] is None
    assert result.details["max"] is None
    assert result.details["avg"] is None
    assert result.details["count"] == 0


def test_column_length_stats_empty_strings():
    """Test string length statistics with empty strings."""
    metric = ColumnLengthStats()
    lf = pl.LazyFrame({"text": ["", "a", "", "bbb"]})

    result = metric(lf.select("text"))

    # Lengths: 0, 1, 0, 3 -> avg: 1.0
    assert result.value == pytest.approx(1.0)
    assert result.details["min"] == 0
    assert result.details["max"] == 3
    assert result.details["avg"] == pytest.approx(1.0)
    assert result.details["count"] == 4


def test_column_length_stats_non_string_column():
    """Test string length statistics returns None for non-string columns."""
    metric = ColumnLengthStats()
    lf = pl.LazyFrame({"num": [1, 2, 3, 4]})

    result = metric(lf.select("num"))

    assert result.value is None
    assert result.error is not None
    assert "not a string type" in result.error


def test_column_length_stats_empty_dataframe():
    """Test string length statistics with empty DataFrame."""
    metric = ColumnLengthStats()
    lf = pl.LazyFrame(schema={"text": pl.String})

    result = metric(lf.select("text"))

    assert result.value is None
    assert result.details["count"] == 0
