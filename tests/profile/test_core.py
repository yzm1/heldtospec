import polars as pl
import pytest

from quivra.profile.core import profile_table


def test_profile_table_basic():
    df = pl.DataFrame({"num": [1, 2, 3], "str": ["a", "b", "c"]})

    profile = profile_table(df, name="test")

    assert profile.name == "test"
    assert profile.row_count == 3
    assert profile.column_count == 2
    assert "num" in profile.columns
    assert "str" in profile.columns

    assert profile.columns["num"].numeric_stats is not None
    assert profile.columns["str"].string_stats is not None


def test_profile_table_minimal():
    df = pl.DataFrame({"num": [1, 2, 3]})
    profile = profile_table(df, minimal=True)

    assert profile.columns["num"].numeric_stats is None
