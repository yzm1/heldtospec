import polars as pl

from quivra.profile.core import profile_table
from quivra.profile.insights import generate_insights


def test_insights_empty_table():
    df = pl.DataFrame({})
    profile = profile_table(df)
    # generate_insights is called inside profile_table if not minimal
    # but let's verify it works

    assert "Table is empty" in profile.warnings


def test_insights_nulls():
    df = pl.DataFrame(
        {
            "all_null": [None, None, None],
            "some_null": [1, None, 2],
            "no_null": [1, 2, 3],
        }
    )
    profile = profile_table(df)

    assert "Column is completely empty" in profile.columns["all_null"].warnings
    assert "High null percentage: 100.0%" in profile.columns["all_null"].warnings

    # 1/3 is 33% -> High null percentage (>50 is high, >5 is moderate)
    # Wait, 33% is not > 50. It is > 5.
    assert "Moderate null percentage: 33.3%" in profile.columns["some_null"].warnings

    # no_null is unique so it gets a warning about candidate key
    assert "Unique column (candidate key)" in profile.columns["no_null"].warnings
    assert "Unique column (candidate key)" not in profile.columns["some_null"].warnings
    assert "Constant column (single value)" not in profile.columns["all_null"].warnings


def test_insights_constant():
    df = pl.DataFrame({"constant": ["a", "a", "a"], "unique": ["a", "b", "c"]})
    profile = profile_table(df)

    assert "Constant column (single value)" in profile.columns["constant"].warnings
    assert "Unique column (candidate key)" in profile.columns["unique"].warnings


def test_insights_numeric():
    df = pl.DataFrame({"zeros": [0, 0, 0, 1], "constant_num": [1, 1, 1, 1]})
    profile = profile_table(df)

    # 3/4 = 75% zeros
    assert "High zero percentage: 75.0%" in profile.columns["zeros"].warnings
    assert "Constant column (single value)" in profile.columns["constant_num"].warnings
