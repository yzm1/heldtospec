# tests/metrics/test_metrics_basic_stats.py
import polars as pl
import pytest

try:
    from metrics.basic_stats import (
        ColumnMax,
        ColumnMean,
        ColumnMedian,
        ColumnMin,
        ColumnNullPercentage,
        ColumnStddev,
        ColumnUniquenessPercentage,
        DataExistsInSlice,
        RowCount,
    )

    METRICS_BASIC_AVAILABLE = True
except ImportError:
    METRICS_BASIC_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_BASIC_AVAILABLE, reason="Basic stats metrics not found"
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
    assert metric(basic_lf) == 1
    assert metric(empty_lf) == 0
    assert metric(all_null_lf) == 1


def test_row_count(basic_lf, empty_lf, all_null_lf):
    metric = RowCount()
    assert metric(basic_lf) == 5
    assert metric(empty_lf) == 0
    assert metric(all_null_lf) == 3


def test_column_null_percentage(basic_lf, empty_lf, all_null_lf):
    metric = ColumnNullPercentage()
    assert metric(basic_lf.select("col_a")) == pytest.approx(20.0)
    assert metric(basic_lf.select("col_b")) == pytest.approx(0.0)
    assert metric(all_null_lf.select("col_n")) == pytest.approx(100.0)
    # FIXED: Metric was returning None, now should return 0.0 for empty input
    assert metric(empty_lf) == pytest.approx(0.0)


def test_column_uniqueness_percentage(basic_lf, empty_lf, all_null_lf):
    metric = ColumnUniquenessPercentage()
    assert metric(basic_lf.select("col_a")) == pytest.approx(75.0)
    assert metric(basic_lf.select("col_b")) == pytest.approx(60.0)
    assert metric(all_null_lf.select("col_n")) == pytest.approx(100.0)
    assert metric(empty_lf) == pytest.approx(100.0)


def test_column_mean(basic_lf, empty_lf, all_null_lf):
    metric = ColumnMean()
    assert metric(basic_lf.select("col_a")) == pytest.approx(2.0)
    assert metric(basic_lf.select("col_b")) is None
    assert metric(all_null_lf.select("col_n")) is None
    assert metric(empty_lf) is None


def test_column_stddev(basic_lf, empty_lf, all_null_lf):
    """Test standard deviation calculation."""
    metric = ColumnStddev()
    # col_a = [1, 2, 3, 2, None] -> non-null: [1, 2, 3, 2]
    # mean = 2.0, variance = ((1-2)^2 + (2-2)^2 + (3-2)^2 + (2-2)^2)/4 = 2/4 = 0.5
    # However, Polars uses sample std (ddof=1 by default), so:
    # variance = ((1-2)^2 + (2-2)^2 + (3-2)^2 + (2-2)^2)/3 = 2/3
    # std = sqrt(2/3) ≈ 0.8165
    assert metric(basic_lf.select("col_a")) == pytest.approx(0.8165, abs=0.001)
    assert metric(basic_lf.select("col_b")) is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")) is None
    assert metric(empty_lf) is None


def test_column_min(basic_lf, empty_lf, all_null_lf):
    """Test minimum value calculation."""
    metric = ColumnMin()
    # col_a = [1, 2, 3, 2, None] -> min = 1
    assert metric(basic_lf.select("col_a")) == pytest.approx(1.0)
    assert metric(basic_lf.select("col_b")) is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")) is None
    assert metric(empty_lf) is None


def test_column_max(basic_lf, empty_lf, all_null_lf):
    """Test maximum value calculation."""
    metric = ColumnMax()
    # col_a = [1, 2, 3, 2, None] -> max = 3
    assert metric(basic_lf.select("col_a")) == pytest.approx(3.0)
    assert metric(basic_lf.select("col_b")) is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")) is None
    assert metric(empty_lf) is None


def test_column_median(basic_lf, empty_lf, all_null_lf):
    """Test median value calculation."""
    metric = ColumnMedian()
    # col_a = [1, 2, 3, 2, None] -> non-null sorted: [1, 2, 2, 3] -> median = 2
    assert metric(basic_lf.select("col_a")) == pytest.approx(2.0)
    assert metric(basic_lf.select("col_b")) is None  # Non-numeric
    assert metric(all_null_lf.select("col_n")) is None
    assert metric(empty_lf) is None


def test_column_min_max_edge_cases():
    """Test min/max with edge cases like single value, negative numbers."""
    single_value_lf = pl.LazyFrame({"val": [42.0]})
    negative_lf = pl.LazyFrame({"val": [-10, -5, -20, 0, 5]})

    min_metric = ColumnMin()
    max_metric = ColumnMax()

    # Single value
    assert min_metric(single_value_lf) == pytest.approx(42.0)
    assert max_metric(single_value_lf) == pytest.approx(42.0)

    # Negative numbers
    assert min_metric(negative_lf) == pytest.approx(-20.0)
    assert max_metric(negative_lf) == pytest.approx(5.0)


def test_column_median_even_odd_counts():
    """Test median with even and odd number of values."""
    odd_count_lf = pl.LazyFrame({"val": [1, 2, 3]})
    even_count_lf = pl.LazyFrame({"val": [1, 2, 3, 4]})

    metric = ColumnMedian()

    # Odd count: median is middle value (2)
    assert metric(odd_count_lf) == pytest.approx(2.0)

    # Even count: median is average of two middle values (2.5)
    assert metric(even_count_lf) == pytest.approx(2.5)
