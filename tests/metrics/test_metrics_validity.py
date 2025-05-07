# tests/metrics/test_metrics_validity.py
import polars as pl
import pytest

try:
    # Use relative path assuming tests/ is sibling to src/
    from metrics.validity_checks import AdoptionCategoryCheck, TRLValueRangeCheck
    from quivra.log import logger

    METRICS_VALIDITY_AVAILABLE = True
except ImportError:
    METRICS_VALIDITY_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_VALIDITY_AVAILABLE, reason="Validity check metrics not found"
)


@pytest.fixture
def trl_scores_lf():
    return pl.LazyFrame(
        {"trl": pl.Series([1, 5, 9, 0, 10, None, 7.5], dtype=pl.Float64)}
    )


def test_trl_range_check(trl_scores_lf):
    metric = TRLValueRangeCheck()
    # 6 non-null values: 1, 5, 9, 0, 10, 7.5
    # 4 in range [1, 9]: 1, 5, 9, 7.5
    assert metric(trl_scores_lf.select("trl")) == pytest.approx((4 / 6) * 100)


def test_trl_range_check_all_valid():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": pl.Series([1, 9, 5], dtype=pl.Float64)})
    assert metric(df.select("trl")) == pytest.approx(100.0)


def test_trl_range_check_all_null():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": pl.Series([None, None], dtype=pl.Float64)})
    # Metric counts non-nulls (0), returns 100% if non_null_count is 0
    assert metric(df.select("trl")) == pytest.approx(100.0)


def test_trl_range_check_empty():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": pl.Series([], dtype=pl.Float64)})
    # Metric counts non-nulls (0), returns 100% if non_null_count is 0
    assert metric(df.select("trl")) == pytest.approx(100.0)


def test_trl_range_check_wrong_type():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": ["a", "b"]})
    # Metric should return None for non-numeric types
    assert metric(df.select("trl")) is None


@pytest.fixture
def adoption_cats_lf():
    return pl.LazyFrame(
        {
            "cat": [
                "Innovators",
                "Early Adopters",
                "Laggards",
                "Unknown",  # Invalid
                None,  # Null
                "Early Majority",
            ]
        }
    )


def test_adoption_category_check(adoption_cats_lf):
    metric = AdoptionCategoryCheck()
    # 5 non-null values: Innovators, Early Adopters, Laggards, Unknown, Early Majority
    # 4 valid values: Innovators, Early Adopters, Laggards, Early Majority
    # Expected: (4 / 5) * 100 = 80.0
    assert metric(adoption_cats_lf.select("cat")) == pytest.approx(80.0)


def test_adoption_category_all_valid():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": ["Innovators", "Laggards"]})
    assert metric(df.select("cat")) == pytest.approx(100.0)


def test_adoption_category_all_null():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": [None, None]})
    # FIXED: Metric now returns None for non-String types (including Null type)
    result = metric(df.select("cat"))
    assert result is None, f"Expected None but got {result}"


def test_adoption_category_empty():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": pl.Series([], dtype=pl.String)})
    # Metric counts non-nulls (0), returns 100% if non_null_count is 0
    assert metric(df.select("cat")) == pytest.approx(100.0)


def test_adoption_category_wrong_type():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": [1, 2]})
    # Metric should return None for non-String types
    assert metric(df.select("cat")) is None
