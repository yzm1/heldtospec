# tests/integration/test_ingest_dag.py
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

# Assuming src layout, adjust imports if flat
from quivra.config import Dataset, FileSpec, JoinRule
from quivra.dag import build_dataset
from quivra.errors import DataIngestError, DataJoinError  # Added DataIngestError


def test_build_single_csv(sample_csv_path: Path):
    ds_config = Dataset(
        name="d1", files=[FileSpec(alias="f1", path=str(sample_csv_path))]
    )
    lf = build_dataset(ds_config)
    assert isinstance(lf, pl.LazyFrame)
    assert "value1" in lf.collect_schema().names()
    assert lf.collect().height == 4


def test_build_cols_rename_filter(sample_csv_path: Path):
    fs = FileSpec(
        alias="f1",
        path=str(sample_csv_path),
        cols=["id", "value1"],
        rename={"value1": "VALUE_ONE"},
        row_query="VALUE_ONE > 11",
    )
    ds_config = Dataset(name="d1", files=[fs])
    lf = build_dataset(ds_config)
    # Original sample_csv_path has value1: [10, 12, 100, 105]
    # Filter VALUE_ONE > 11 yields: [12, 100, 105]
    # Corresponding IDs are 2, 3, 4
    expected_df = pl.DataFrame({"id": [2, 3, 4], "VALUE_ONE": [12, 100, 105]})
    # Collect and sort for reliable comparison; relax dtype check for simplicity in test
    assert_frame_equal(lf.sort("id").collect(), expected_df.sort("id"))


def test_build_join_simple(sample_csv_path: Path, sample_json_path: Path):
    ds_config = Dataset(
        name="join_ds",
        files=[
            FileSpec(alias="csv", path=str(sample_csv_path), cols=["id", "value1"]),
            FileSpec(alias="json", path=str(sample_json_path), cols=["id", "name"]),
        ],
        join=[JoinRule(left="csv.id", right="json.id", how="inner")],
    )
    lf = build_dataset(ds_config)
    final_cols = lf.collect_schema().names()
    assert "value1" in final_cols
    assert "name" in final_cols  # 'name' is unique to json part, no suffix needed
    assert lf.collect().height == 3


def test_build_join_col_missing(sample_csv_path: Path, sample_json_path: Path):
    ds_config = Dataset(
        name="bad_join",
        files=[
            FileSpec(alias="c", path=str(sample_csv_path)),
            FileSpec(alias="j", path=str(sample_json_path)),
        ],
        join=[JoinRule(left="c.nonexistent", right="j.id")],
    )
    with pytest.raises(DataJoinError, match="Left join column 'nonexistent' not found"):
        build_dataset(ds_config)


def test_build_nested_json_data_path(sample_nested_json_path: Path):
    fs = FileSpec(
        alias="f_nested", path=str(sample_nested_json_path), data_path="results"
    )
    ds_config = Dataset(name="nested_ds", files=[fs])
    lf = build_dataset(ds_config)
    final_cols = lf.collect_schema().names()
    # After _apply_data_path extracts 'results' (which becomes a struct column)
    # and then unnests it, the fields should be top-level.
    assert "item_id" in final_cols
    assert "score" in final_cols
    assert "details" in final_cols  # 'details' itself is a struct column
    assert lf.collect().height == 3


def test_build_nested_json_data_path_unnest(sample_nested_json_path: Path):
    fs = FileSpec(
        alias="f_nested", path=str(sample_nested_json_path), data_path="results"
    )
    ds_config = Dataset(name="nested_ds", files=[fs])
    # _apply_data_path should have unnested 'results', making 'details' a top-level struct
    lf = build_dataset(ds_config).unnest("details")  # Explicitly unnest 'details'

    df_collected = lf.collect()
    assert "item_id" in df_collected.columns
    assert "score" in df_collected.columns
    assert "valid" in df_collected.columns  # From unnested 'details'
    assert "count" in df_collected.columns  # From unnested 'details'
    assert df_collected.height == 3


def test_build_csv_normalize_json_col(sample_csv_with_json_path: Path):
    fs = FileSpec(
        alias="f_json_col",
        path=str(sample_csv_with_json_path),
        json_columns_to_normalize=["attributes"],
    )
    ds_config = Dataset(name="norm_ds", files=[fs])
    lf = build_dataset(ds_config)
    final_cols = lf.collect_schema().names()

    assert "record_id" in final_cols
    assert "other_data" in final_cols
    # FIXED: Assertions now check for un-prefixed columns after unnest
    assert "color" in final_cols
    assert "size" in final_cols
    assert "extra" in final_cols
    # Verify original 'attributes' column is dropped
    assert "attributes" not in final_cols
    collected_df = lf.collect()
    assert collected_df["color"][0] == "red"
    assert collected_df["extra"][1] is True  # JSON true -> Python True
    # Check the third row where 'extra' was missing in the JSON
    assert collected_df["extra"][2] is None
