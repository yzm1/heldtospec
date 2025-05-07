# tests/metrics/test_metrics_basic_stats.py
import polars as pl
import pytest

try:
    from metrics.basic_stats import ColumnMean
    from metrics.basic_stats import ColumnNullPercentage
    from metrics.basic_stats import ColumnUniquenessPercentage
    from metrics.basic_stats import DataExistsInSlice
    from metrics.basic_stats import RowCount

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
    assert metric(empty_lf) == 0.0  # FIXED: Expect 0.0 for empty input


def test_column_uniqueness_percentage(basic_lf, empty_lf, all_null_lf):
    metric = ColumnUniquenessPercentage()
    assert metric(basic_lf.select("col_a")) == pytest.approx(75.0)
    assert metric(basic_lf.select("col_b")) == pytest.approx(60.0)
    assert metric(all_null_lf.select("col_n")) == pytest.approx(
        100.0
    )  # FIXED: Expect 100% for all-null
    assert metric(empty_lf) == pytest.approx(100.0)  # Keep 100% for empty


def test_column_mean(basic_lf, empty_lf, all_null_lf):
    metric = ColumnMean()
    assert metric(basic_lf.select("col_a")) == pytest.approx(2.0)
    assert metric(basic_lf.select("col_b")) is None
    assert metric(all_null_lf.select("col_n")) is None
    assert metric(empty_lf) is None
