# tests/unit/test_scope_helpers.py
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from quivra.errors import ConfigError, ScopeError
from quivra.scopes.helpers import (
    _range,
    horizontal,
    horizontal_slice_aggregate,
    impact,
    vertical_iter,
    vertical_multi,
)


@pytest.fixture
def sample_df_for_range():
    return pl.LazyFrame({"A": [1], "B": [2], "C": [3], "D": [4], "E": [5]})


@pytest.fixture
def sample_df_vertical():
    return pl.LazyFrame(
        {"id": ["g1", "g1", "g2", "g2"], "val": [10, 20, 30, 40], "order": [1, 2, 2, 1]}
    )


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


def test_range_no_cols(caplog):
    df = pl.LazyFrame({})
    with caplog.at_level("WARNING"):
        res = _range(df, "A,B")
        assert res.collect_schema().names() == []
        assert "Horizontal view: DataFrame has no columns" in caplog.text


# --- vertical_iter tests ---


def test_vertical_iter_valid(sample_df_vertical):
    # Should yield 2 groups
    results = list(vertical_iter(sample_df_vertical, "id", "order"))
    assert len(results) == 2

    # Check first group (g1)
    df1, meta1 = results[0]
    assert meta1["id"] == "g1"
    assert meta1["column_list"] == ["id", "val", "order"]

    # Verify sorting by order
    res1 = df1.collect()
    assert res1["order"].to_list() == [1, 2]
    assert res1["val"].to_list() == [10, 20]

    # Check second group (g2)
    df2, meta2 = results[1]
    assert meta2["id"] == "g2"

    # Verify sorting by order (input was 2, 1 -> should be 1, 2)
    res2 = df2.collect()
    assert res2["order"].to_list() == [1, 2]
    assert res2["val"].to_list() == [40, 30]


def test_vertical_iter_missing_cols(sample_df_vertical):
    with pytest.raises(ConfigError, match="vertical-iter: id_col 'missing' missing"):
        list(vertical_iter(sample_df_vertical, "missing", "order"))

    with pytest.raises(ConfigError, match="vertical-iter: order_col 'missing' missing"):
        list(vertical_iter(sample_df_vertical, "id", "missing"))


def test_vertical_iter_error_propagation(sample_df_vertical):
    # Mock select to raise exception (happens when getting unique IDs)
    class BrokenLF:
        def collect_schema(self):
            class Schema:
                def names(self):
                    return ["id", "order"]

            return Schema()

        def select(self, *args):
            raise ValueError("Boom")

    with pytest.raises(ScopeError, match="Error in 'vertical-iter': Boom"):
        list(vertical_iter(BrokenLF(), "id", "order"))


# --- vertical_multi tests ---


def test_vertical_multi(sample_df_vertical):
    results = list(vertical_multi(sample_df_vertical))
    assert len(results) == 1
    df, meta = results[0]
    assert meta == {}
    assert_frame_equal(df.collect(), sample_df_vertical.collect())


# --- horizontal tests ---


def test_horizontal_valid(sample_df_for_range):
    results = list(horizontal(sample_df_for_range, "B,D"))
    assert len(results) == 1
    df, meta = results[0]
    assert meta == {}
    assert df.collect_schema().names() == ["B", "C", "D"]


def test_horizontal_config_error(sample_df_for_range):
    # Should propagate ConfigError from _range
    with pytest.raises(ConfigError, match="Start column 'X' not found"):
        list(horizontal(sample_df_for_range, "X,D"))


def test_horizontal_generic_error():
    # Mock _range to raise generic exception
    with pytest.raises(ScopeError, match="Error in 'horizontal' scope: Boom"):
        # We can't easily mock _range since it's imported in the module under test.
        # But we can pass an invalid dataframe that causes _range to fail with something other than ConfigError
        # _range calls df.collect_schema().names(). If we pass something that fails there...
        class BrokenLF:
            def collect_schema(self):
                raise ValueError("Boom")

        list(horizontal(BrokenLF(), "A,B"))


# --- horizontal_slice_aggregate tests ---


def test_horizontal_slice_aggregate_valid(sample_df_for_range):
    results = list(horizontal_slice_aggregate(sample_df_for_range, "B,D"))
    assert len(results) == 1
    df, meta = results[0]
    assert meta == {"column_range_applied": "B,D"}
    assert df.collect_schema().names() == ["B", "C", "D"]


def test_horizontal_slice_aggregate_config_error(sample_df_for_range):
    with pytest.raises(ConfigError):
        list(horizontal_slice_aggregate(sample_df_for_range, "X,D"))


def test_horizontal_slice_aggregate_generic_error():
    class BrokenLF:
        def collect_schema(self):
            raise ValueError("Boom")

    with pytest.raises(
        ScopeError, match="Error in 'horizontal_slice_aggregate' scope: Boom"
    ):
        list(horizontal_slice_aggregate(BrokenLF(), "A,B"))


# --- impact tests ---


@pytest.fixture
def sample_df_impact():
    return pl.LazyFrame(
        {
            "grp": ["A", "A", "B"],
            "pred1": [1, 2, 3],
            "pred2": [4, 5, 6],
            "target1": [10, 20, 30],
            "target2": [100, 200, 300],
        }
    )


def test_impact_no_grouping(sample_df_impact):
    predictors = ["pred1", "pred2"]
    targets = ["target1", "target2"]

    results = list(impact(sample_df_impact, predictors, targets, []))

    # Should yield 2 results (one for each target)
    assert len(results) == 2

    # First target
    (X1, y1), meta1 = results[0]
    assert meta1["target"] == "target1"
    assert X1.collect_schema().names() == predictors
    assert y1.name == "target1"
    assert len(y1) == 3

    # Second target
    (X2, y2), meta2 = results[1]
    assert meta2["target"] == "target2"
    assert y2.name == "target2"


def test_impact_with_grouping(sample_df_impact):
    predictors = ["pred1"]
    targets = ["target1"]
    group_by = ["grp"]

    results = list(impact(sample_df_impact, predictors, targets, group_by))

    # Should yield 2 results (2 groups * 1 target)
    assert len(results) == 2

    # Results order depends on group iteration, usually sorted by group key
    # Group A
    (X_A, y_A), meta_A = results[0]
    assert meta_A["grp"] == "A"
    assert meta_A["target"] == "target1"
    assert len(y_A) == 2

    # Group B
    (X_B, y_B), meta_B = results[1]
    assert meta_B["grp"] == "B"
    assert meta_B["target"] == "target1"
    assert len(y_B) == 1


def test_impact_missing_cols(sample_df_impact):
    with pytest.raises(ConfigError, match="impact view: Missing columns: .*missing.*"):
        list(impact(sample_df_impact, ["pred1"], ["missing"], []))


def test_impact_target_in_predictors(sample_df_impact, caplog):
    # Should warn but proceed
    with caplog.at_level("WARNING"):
        results = list(impact(sample_df_impact, ["pred1", "target1"], ["target1"], []))
        assert len(results) == 1
        assert "Target 'target1' also in predictors" in caplog.text


def test_impact_generic_error():
    class BrokenLF:
        def collect_schema(self):
            class Schema:
                def names(self):
                    return ["p", "t"]

            return Schema()

        def clone(self):
            return self

        def select(self, *args):
            raise ValueError("Boom")

    with pytest.raises(
        ScopeError,
        match="Error in impact view group 'all_data', target 'unknown': Boom",
    ):
        list(impact(BrokenLF(), ["p"], ["t"], []))
