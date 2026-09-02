# tests/metrics/test_metrics_validity.py
import os
import sys

import polars as pl
import pytest

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from heldtospec.metrics.validity_checks import (
    enum_check,
    range_check,
    regex_match,
    type_mismatch_check,
    unique_key_check,
)


def test_regex_match_case_sensitive_and_insensitive():
    lf = pl.LazyFrame({"code": ["ABC", "ABD", "abC", None]})

    assert regex_match(lf.select("code"), pattern=r"^[A-Z]{3}$").value == pytest.approx(
        (2 / 3) * 100, abs=0.01
    )
    assert regex_match(
        lf.select("code"), pattern=r"^[A-Z]{3}$", case_sensitive=False
    ).value == pytest.approx(100.0)


def test_regex_match_invalid_pattern_raises():
    lf = pl.LazyFrame({"code": ["ABC"]})
    with pytest.raises(ValueError, match="Invalid regex pattern"):
        regex_match(lf.select("code"), pattern=r"(")


def test_range_check_basic_and_overlap():
    lf = pl.LazyFrame({"v": [0.0, 5.0, 10.0, 15.0, None]})
    # non-null = 4; in [5, 12] are 5 and 10 => 2/4 = 50%
    assert range_check(lf.select("v"), min=5.0, max=12.0).value == pytest.approx(50.0)


def test_range_check_non_numeric_and_invalid_bounds():
    assert (
        range_check(pl.LazyFrame({"s": ["a", "b"]}).select("s"), min=0.0, max=1.0).value
        is None
    )

    lf = pl.LazyFrame({"v": [1.0]})
    with pytest.raises(ValueError, match="min"):
        range_check(lf.select("v"), min=2.0, max=1.0)


def test_enum_check_basic_and_missing_allowed():
    lf = pl.LazyFrame({"cat": ["a", "c", None, "b"]})
    # non-null = 3; allowed hits are a,b => 2/3
    assert enum_check(lf.select("cat"), allowed=["a", "b"]).value == pytest.approx(
        (2 / 3) * 100, abs=0.01
    )
    assert enum_check(lf.select("cat"), allowed=["x"]).value == pytest.approx(0.0)


def test_enum_check_all_null_is_undefined():
    """ASSERTED THE DEFECT, and the old name said so: `..._all_null_is_100`
    pinned "every value is allowed" about a column with no values, which passes
    a `min: 100` gate on nothing. A percentage over an empty denominator is
    undefined (Finding 247); a *count* metric may honestly return 0 for the
    same input, and `allowed_values` does."""
    lf = pl.LazyFrame({"cat": [None, None]})
    result = enum_check(lf.select("cat"), allowed=["a"])
    assert result.value is None
    assert result.error


def test_unique_key_check_all_unique():
    lf = pl.LazyFrame({"id": [1, 2, 3], "name": ["a", "b", "c"]})
    assert unique_key_check(lf, columns=["id"]).value == pytest.approx(100.0)
    assert unique_key_check(lf, columns=["id", "name"]).value == pytest.approx(100.0)


def test_unique_key_check_with_duplicates():
    lf = pl.LazyFrame({"id": [1, 2, 2, 3], "val": [10, 20, 30, 40]})
    # 4 rows, 3 unique keys => 75%
    assert unique_key_check(lf, columns=["id"]).value == pytest.approx(75.0)


def test_unique_key_check_missing_column():
    lf = pl.LazyFrame({"id": [1, 2]})
    assert unique_key_check(lf, columns=["missing"]).value is None


def test_unique_key_check_empty_columns_raises():
    lf = pl.LazyFrame({"id": [1]})
    with pytest.raises(ValueError, match="cannot be empty"):
        unique_key_check(lf, columns=[])


def test_type_mismatch_all_numeric_strings():
    lf = pl.LazyFrame({"val": ["123", "456.7", "-89"]})
    assert type_mismatch_check(lf.select("val")).value == pytest.approx(100.0)


def test_type_mismatch_mixed_strings():
    lf = pl.LazyFrame({"val": ["123", "abc", "45.6", None]})
    # 3 non-null, 2 numeric => 66.67%
    assert type_mismatch_check(lf.select("val")).value == pytest.approx(
        (2 / 3) * 100, abs=0.01
    )


def test_type_mismatch_numeric_column_is_zero():
    lf = pl.LazyFrame({"val": [1, 2, 3]})
    assert type_mismatch_check(lf.select("val")).value == pytest.approx(0.0)


def test_type_mismatch_non_applicable():
    lf = pl.LazyFrame({"val": [True, False]})
    assert type_mismatch_check(lf.select("val")).value is None
