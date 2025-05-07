import polars as pl
import pytest

try:
    from metrics.validity_checks import AdoptionCategoryCheck
    from metrics.validity_checks import TRLValueRangeCheck

    METRICS_VALIDITY_AVAILABLE = True
except ImportError:
    METRICS_VALIDITY_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not METRICS_VALIDITY_AVAILABLE, reason="Validity check metrics not found"
)


@pytest.fixture
def trl_scores_lf():
    return pl.LazyFrame({"trl": [1, 5, 9, 0, 10, None, 7.5]})


def test_trl_range_check(trl_scores_lf):
    metric = TRLValueRangeCheck()
    assert metric(trl_scores_lf.select("trl")) == pytest.approx((4 / 6) * 100)


def test_trl_range_check_all_valid():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": [1, 9, 5]})
    assert metric(df.select("trl")) == pytest.approx(100.0)


def test_trl_range_check_all_null():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": [None, None]})
    assert metric(df.select("trl")) == pytest.approx(100.0)  # FIXED: Expect 100.0


def test_trl_range_check_empty():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": pl.Series([], dtype=pl.Int64)})  # Ensure dtype
    assert metric(df.select("trl")) == pytest.approx(100.0)  # FIXED: Expect 100.0


def test_trl_range_check_wrong_type():
    metric = TRLValueRangeCheck()
    df = pl.LazyFrame({"trl": ["a", "b"]})
    assert metric(df.select("trl")) is None


@pytest.fixture
def adoption_cats_lf():
    return pl.LazyFrame(
        {
            "cat": [
                "Innovators",
                "Early Adopters",
                "Laggards",
                "Unknown",
                None,
                "Early Majority",
            ]
        }
    )


def test_adoption_category_check(adoption_cats_lf):
    metric = AdoptionCategoryCheck()
    assert metric(adoption_cats_lf.select("cat")) == pytest.approx(80.0)


def test_adoption_category_all_valid():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": ["Innovators", "Laggards"]})
    assert metric(df.select("cat")) == pytest.approx(100.0)


def test_adoption_category_all_null():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": [None, None]})
    assert metric(df.select("cat")) == pytest.approx(100.0)  # FIXED: Expect 100.0


def test_adoption_category_empty():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": pl.Series([], dtype=pl.String)})  # Ensure dtype
    assert metric(df.select("cat")) == pytest.approx(100.0)  # FIXED: Expect 100.0


def test_adoption_category_wrong_type():
    metric = AdoptionCategoryCheck()
    df = pl.LazyFrame({"cat": [1, 2]})
    assert metric(df.select("cat")) is None
