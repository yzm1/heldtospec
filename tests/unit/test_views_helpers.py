# tests/unit/test_views_helpers.py
import polars as pl
import pytest

from quivra.errors import ConfigError
from quivra.views import _range


@pytest.fixture
def sample_df_for_range():
    return pl.LazyFrame({"A": [1], "B": [2], "C": [3], "D": [4], "E": [5]})


def test_range_valid(sample_df_for_range):
    res = _range(sample_df_for_range, "B,D")
    assert res.columns == ["B", "C", "D"]


def test_range_with_whitespace(sample_df_for_range):
    res = _range(sample_df_for_range, "  B , D  ")
    assert res.columns == ["B", "C", "D"]


def test_range_single_col(sample_df_for_range):
    res = _range(sample_df_for_range, "C,C")
    assert res.columns == ["C"]


def test_range_start_after_end(sample_df_for_range):
    res = _range(sample_df_for_range, "D,B")
    assert res.columns == []


def test_range_invalid_format():
    # FIXED: Update match pattern to be less specific but capture the core issue
    with pytest.raises(ConfigError, match="Invalid column_range format: 'A'"):
        _range(pl.LazyFrame(), "A")
    with pytest.raises(ConfigError, match="Invalid column_range format: 'A,'"):
        _range(pl.LazyFrame(), "A,")
    with pytest.raises(ConfigError, match="Start/end columns cannot be empty"):
        _range(pl.LazyFrame(), ",")


def test_range_cols_not_found(sample_df_for_range):
    # FIXED: Update match pattern
    with pytest.raises(ConfigError, match="Start column 'X' not found"):
        _range(sample_df_for_range, "X,C")
    with pytest.raises(ConfigError, match="End column 'Y' not found"):
        _range(sample_df_for_range, "A,Y")
