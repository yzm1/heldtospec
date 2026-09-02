from unittest.mock import MagicMock, patch

import polars as pl
import pytest
from polars.exceptions import ComputeError

from heldtospec.config import (
    DataSourceDefinition,
    DegradationPolicy,
    FileSource,
    JoinRule,
)
from heldtospec.dag import (
    _base_frame,
    _execute_join,
    _missing_right_dependency,
    _require_join_columns,
    build_dataset,
)
from heldtospec.errors import ConfigError, DataJoinError


@pytest.fixture
def mock_load_source():
    with patch("heldtospec.dag.load_source") as mock:
        yield mock


def test_build_dataset_no_files():
    ds = DataSourceDefinition(name="test_ds", files=[])
    with pytest.raises(DataJoinError, match="has no sources defined"):
        build_dataset(ds)


def test_build_dataset_undefined_join_alias_raises(mock_load_source):
    """A join naming an alias that is not defined anywhere is a config typo.

    This used to be skipped with only a warning - even under a strict policy -
    so the join the user configured never ran and the build still succeeded,
    returning a silently incomplete dataset. It is now an error that names the
    known aliases.
    """
    f1 = FileSource(alias="a1", path="p1")
    f2 = FileSource(alias="a2", path="p2")
    join = JoinRule(left="a1.id", right="a3.id", how="inner")  # a3 is not defined
    ds = DataSourceDefinition(name="test_ds", files=[f1, f2], join=[join])

    mock_load_source.side_effect = [
        pl.DataFrame({"id": [1]}).lazy(),
        pl.DataFrame({"id": [1]}).lazy(),
    ]

    with pytest.raises(ConfigError, match="not defined in this dataset"):
        build_dataset(ds)


def test_build_dataset_join_alias_that_failed_to_load_is_skipped(
    mock_load_source, caplog
):
    """Distinct from the typo case: the alias IS defined, but its source failed.

    That is a degradation decision, so a permissive policy may still skip the
    join and continue. Only an *undefined* alias is unconditionally an error.
    """
    import logging

    f1 = FileSource(alias="a1", path="p1")
    f2 = FileSource(alias="a2", path="p2")
    join = JoinRule(left="a1.id", right="a2.id", how="inner")
    ds = DataSourceDefinition(name="test_ds", files=[f1, f2], join=[join])

    # a2 fails to load; a1 succeeds.
    mock_load_source.side_effect = [
        pl.DataFrame({"id": [1]}).lazy(),
        OSError("boom"),
    ]

    with caplog.at_level(logging.WARNING):
        build_dataset(ds, degradation_policy=DegradationPolicy(continue_on_error=True))
    assert "failed to load" in caplog.text


def test_build_dataset_missing_column(mock_load_source):
    # Setup: 2 files, join refers to missing column
    f1 = FileSource(alias="a1", path="p1")
    f2 = FileSource(alias="a2", path="p2")
    join = JoinRule(left="a1.id", right="a2.missing_col", how="inner")
    ds = DataSourceDefinition(name="test_ds", files=[f1, f2], join=[join])

    mock_load_source.side_effect = [
        pl.DataFrame({"id": [1]}).lazy(),
        pl.DataFrame({"id": [1]}).lazy(),  # No 'missing_col'
    ]

    with pytest.raises(
        DataJoinError, match="Right join column 'missing_col' not found"
    ):
        build_dataset(ds)


def test_build_dataset_success(mock_load_source):
    # Setup: 2 files, valid join
    f1 = FileSource(alias="a1", path="p1")
    f2 = FileSource(alias="a2", path="p2")
    join = JoinRule(left="a1.id", right="a2.id", how="inner")
    ds = DataSourceDefinition(name="test_ds", files=[f1, f2], join=[join])

    df1 = pl.DataFrame({"id": [1, 2], "val1": ["a", "b"]})
    df2 = pl.DataFrame({"id": [1, 3], "val2": ["x", "y"]})

    mock_load_source.side_effect = [df1.lazy(), df2.lazy()]

    # Note: build_dataset logic currently joins left_df (from frames[l_alias]) with right_df
    # But the loop updates 'current_lf'.
    # Wait, the code in dag.py says:
    # current_lf = left_df_to_join.join(...)
    # It seems it doesn't chain joins on 'current_lf' if the join is not using the result of previous join?
    # Actually, the code uses `frames[l_alias]` and `frames[r_alias]`.
    # It does NOT use `current_lf` as the left side unless `l_alias` points to it?
    # But `frames` is static.
    # Ah, `dag.py` logic seems to assume star schema or independent joins if it just reassigns `current_lf`.
    # Let's check the code again.

    result_lf = build_dataset(ds)
    result_df = result_lf.collect()

    assert result_df.height == 1  # Inner join on id=1
    assert "val1" in result_df.columns
    assert "val2" in result_df.columns  # No collision, so no suffix


def test_base_frame_rejects_a_missing_primary_source():
    dataset = DataSourceDefinition(
        name="test_ds",
        files=[FileSource(alias="primary", path="primary.csv")],
    )

    with pytest.raises(DataJoinError, match="Primary source 'primary' failed"):
        _base_frame(
            dataset,
            {"secondary": pl.LazyFrame({"id": [1]})},
            DegradationPolicy(continue_on_error=True),
        )


def test_missing_right_dependency_is_an_error_under_strict_policy():
    dataset = DataSourceDefinition(
        name="test_ds",
        files=[
            FileSource(alias="left", path="left.csv"),
            FileSource(alias="right", path="right.csv"),
        ],
    )

    with pytest.raises(DataJoinError, match="right dependency 'right' failed"):
        _missing_right_dependency(
            dataset,
            "right",
            "Join left.id <-> right.id",
            {"left": pl.LazyFrame({"id": [1]})},
            DegradationPolicy(continue_on_error=False),
        )


@pytest.mark.parametrize(
    ("frames", "message"),
    [
        ({"right": pl.LazyFrame({"id": [1]})}, "Left alias 'left'"),
        ({"left": pl.LazyFrame({"id": [1]})}, "Right alias 'right'"),
    ],
)
def test_require_join_columns_rejects_missing_aliases(frames, message):
    dataset = DataSourceDefinition(name="test_ds", files=[])

    with pytest.raises(DataJoinError, match=message):
        _require_join_columns(
            dataset,
            "configured join",
            "left",
            "id",
            "right",
            "id",
            frames,
        )


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ComputeError("join failed"), "Polars join operation failed"),
        (RuntimeError("join failed"), "Unexpected error during join"),
    ],
)
def test_execute_join_translates_backend_errors(error, message):
    dataset = DataSourceDefinition(name="test_ds", files=[])
    rule = JoinRule(left="left.id", right="right.id", how="inner")
    left = MagicMock(spec=pl.LazyFrame)
    left.join.side_effect = error
    right = MagicMock(spec=pl.LazyFrame)

    with (
        patch("heldtospec.dag._require_join_columns", return_value=(left, right)),
        pytest.raises(DataJoinError, match=message),
    ):
        _execute_join(
            dataset,
            rule,
            "configured join",
            "left",
            "id",
            "right",
            "id",
            {},
        )
