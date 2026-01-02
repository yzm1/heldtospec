# tests/metrics/test_metrics_validity.py
import polars as pl
import pytest

try:
    # Use relative path assuming tests/ is sibling to src/
    from metrics.validity_checks import (
        AdoptionCategoryCheck,
        TRLValueRangeCheck,
        enum_check,
        range_check,
        regex_match,
        type_mismatch_check,
        unique_key_check,
    )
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


def test_regex_match_case_sensitive_and_insensitive():
    lf = pl.LazyFrame({"code": ["ABC", "ABD", "abC", None]})

    assert regex_match(lf.select("code"), pattern=r"^[A-Z]{3}$") == pytest.approx(
        (2 / 3) * 100, abs=0.01
    )
    assert regex_match(
        lf.select("code"), pattern=r"^[A-Z]{3}$", case_sensitive=False
    ) == pytest.approx(100.0)


def test_regex_match_invalid_pattern_raises():
    lf = pl.LazyFrame({"code": ["ABC"]})
    with pytest.raises(ValueError, match="Invalid regex pattern"):
        regex_match(lf.select("code"), pattern=r"(")


def test_range_check_basic_and_overlap():
    lf = pl.LazyFrame({"v": [0.0, 5.0, 10.0, 15.0, None]})
    # non-null = 4; in [5, 12] are 5 and 10 => 2/4 = 50%
    assert range_check(lf.select("v"), min=5.0, max=12.0) == pytest.approx(50.0)


def test_range_check_non_numeric_and_invalid_bounds():
    assert (
        range_check(pl.LazyFrame({"s": ["a", "b"]}).select("s"), min=0.0, max=1.0)
        is None
    )

    lf = pl.LazyFrame({"v": [1.0]})
    with pytest.raises(ValueError, match="min"):
        range_check(lf.select("v"), min=2.0, max=1.0)


def test_enum_check_basic_and_missing_allowed():
    lf = pl.LazyFrame({"cat": ["a", "c", None, "b"]})
    # non-null = 3; allowed hits are a,b => 2/3
    assert enum_check(lf.select("cat"), allowed=["a", "b"]) == pytest.approx(
        (2 / 3) * 100, abs=0.01
    )
    assert enum_check(lf.select("cat"), allowed=["x"]) == pytest.approx(0.0)


def test_enum_check_all_null_is_100():
    lf = pl.LazyFrame({"cat": [None, None]})
    assert enum_check(lf.select("cat"), allowed=["a"]) == pytest.approx(100.0)


def test_unique_key_check_all_unique():
    lf = pl.LazyFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})
    assert unique_key_check(lf, columns=["id"]) == pytest.approx(100.0)
    assert unique_key_check(lf, columns=["id", "name"]) == pytest.approx(100.0)


def test_unique_key_check_with_duplicates():
    lf = pl.LazyFrame({"id": [1, 2, 2, 3], "val": [10, 20, 30, 40]})
    # 4 rows, 3 unique keys => 75%
    assert unique_key_check(lf, columns=["id"]) == pytest.approx(75.0)


def test_unique_key_check_missing_column():
    lf = pl.LazyFrame({"id": [1, 2]})
    assert unique_key_check(lf, columns=["missing"]) is None


def test_unique_key_check_empty_columns_raises():
    lf = pl.LazyFrame({"id": [1]})
    with pytest.raises(ValueError, match="cannot be empty"):
        unique_key_check(lf, columns=[])


def test_type_mismatch_all_numeric_strings():
    lf = pl.LazyFrame({"val": ["123", "456.7", "-89"]})
    assert type_mismatch_check(lf.select("val")) == pytest.approx(100.0)


def test_type_mismatch_mixed_strings():
    lf = pl.LazyFrame({"val": ["123", "abc", "45.6", None]})
    # 3 non-null, 2 numeric => 66.67%
    assert type_mismatch_check(lf.select("val")) == pytest.approx(
        (2 / 3) * 100, abs=0.01
    )


def test_type_mismatch_numeric_column_is_zero():
    lf = pl.LazyFrame({"val": [1, 2, 3]})
    assert type_mismatch_check(lf.select("val")) == pytest.approx(0.0)


def test_type_mismatch_non_applicable():
    lf = pl.LazyFrame({"val": [True, False]})
    assert type_mismatch_check(lf.select("val")) is None
