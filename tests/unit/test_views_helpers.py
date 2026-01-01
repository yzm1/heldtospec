# tests/unit/test_views_helpers.py
import polars as pl
import pytest
from polars.testing import assert_frame_equal  # Import for potential future use

from quivra.errors import ConfigError
from quivra.views import _range


@pytest.fixture
def sample_df_for_range():
    return pl.LazyFrame({"A": [1], "B": [2], "C": [3], "D": [4], "E": [5]})


def test_range_valid(sample_df_for_range):
    res = _range(sample_df_for_range, "B,D")
    # FIXED: Use collect_schema() to avoid warning
    assert res.collect_schema().names() == ["B", "C", "D"]


def test_range_with_whitespace(sample_df_for_range):
    res = _range(sample_df_for_range, "  B , D  ")
    # FIXED: Use collect_schema()
    assert res.collect_schema().names() == ["B", "C", "D"]


def test_range_single_col(sample_df_for_range):
    res = _range(sample_df_for_range, "C,C")
    # FIXED: Use collect_schema()
    assert res.collect_schema().names() == ["C"]


def test_range_start_after_end(sample_df_for_range):
    res = _range(sample_df_for_range, "D,B")
    # FIXED: Use collect_schema()
    assert res.collect_schema().names() == []


def test_range_invalid_format():
    # Use a dummy frame for error testing where schema is needed
    dummy_lf = pl.LazyFrame({"A": [], "B": []})
    with pytest.raises(ConfigError, match="Invalid column_range format: 'A'"):
        _range(dummy_lf, "A")
    with pytest.raises(ConfigError, match="Invalid column_range format: 'A,'"):
        _range(dummy_lf, "A,")
    with pytest.raises(ConfigError, match="Start/end columns cannot be empty"):
        _range(dummy_lf, ",")


def test_range_cols_not_found(sample_df_for_range):
    with pytest.raises(ConfigError, match="Start column 'X' not found"):
        _range(sample_df_for_range, "X,C")
    with pytest.raises(ConfigError, match="End column 'Y' not found"):
        _range(sample_df_for_range, "A,Y")
