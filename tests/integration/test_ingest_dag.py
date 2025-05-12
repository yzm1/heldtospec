# tests/integration/test_ingest_dag.py
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from quivra.config import DataSourceDefinition, FileSource, JoinRule  # Already updated
from quivra.dag import build_dataset
from quivra.errors import DataIngestError, DataJoinError


# --- Basic Tests ---
def test_build_single_csv(sample_csv_path: Path):
    ds_config = DataSourceDefinition(
        name="d1", files=[FileSource(alias="f1", path=str(sample_csv_path))]
    )
    lf = build_dataset(ds_config)
    assert isinstance(lf, pl.LazyFrame)
    assert "value1" in lf.collect_schema().names()
    assert lf.collect().height == 4


def test_build_cols_rename_filter(sample_csv_path: Path):
    fs = FileSource(
        alias="f1",
        path=str(sample_csv_path),
        cols=["id", "value1"],
        rename={"value1": "VALUE_ONE"},
        row_query="VALUE_ONE > 11",
    )
    ds_config = DataSourceDefinition(name="d1", files=[fs])
    lf = build_dataset(ds_config)
    expected_df = pl.DataFrame({"id": [2, 3, 4], "VALUE_ONE": [12, 100, 105]})

    collected_lf = lf.sort("id").collect()
    # Corrected: Polars uses check_dtypes (plural)
    assert_frame_equal(collected_lf, expected_df.sort("id"), check_dtypes=True)


def test_build_join_simple(sample_csv_path: Path, sample_json_path: Path):
    ds_config = DataSourceDefinition(
        name="join_ds",
        files=[
            FileSource(alias="csv", path=str(sample_csv_path), cols=["id", "value1"]),
            FileSource(alias="json", path=str(sample_json_path), cols=["id", "name"]),
        ],
        join=[JoinRule(left="csv.id", right="json.id", how="inner")],
    )
    lf = build_dataset(ds_config)
    final_cols = lf.collect_schema().names()
    assert "value1" in final_cols
    assert "name_json" in final_cols  # Default suffix is _<right_alias>
    assert lf.collect().height == 3


def test_build_join_col_missing(sample_csv_path: Path, sample_json_path: Path):
    ds_config = DataSourceDefinition(
        name="bad_join",
        files=[
            FileSource(alias="c", path=str(sample_csv_path)),
            FileSource(alias="j", path=str(sample_json_path)),
        ],
        join=[JoinRule(left="c.nonexistent", right="j.id")],
    )
    with pytest.raises(DataJoinError, match="Left join column 'nonexistent' not found"):
        build_dataset(ds_config)


# --- Nested JSON Tests ---
def test_build_nested_json_data_path(sample_nested_json_path: Path):
    fs = FileSource(
        alias="f_nested", path=str(sample_nested_json_path), data_path="results"
    )
    ds_config = DataSourceDefinition(name="nested_ds", files=[fs])
    lf = build_dataset(ds_config)
    final_cols = lf.collect_schema().names()
    assert "item_id" in final_cols
    assert "score" in final_cols
    assert "details" in final_cols
    assert lf.collect().height == 3


def test_build_nested_json_data_path_unnest(sample_nested_json_path: Path):
    fs = FileSource(
        alias="f_nested", path=str(sample_nested_json_path), data_path="results"
    )
    ds_config = DataSourceDefinition(name="nested_ds", files=[fs])
    lf = build_dataset(ds_config).unnest("details")
    df_collected = lf.collect()
    assert "item_id" in df_collected.columns
    assert "score" in df_collected.columns
    assert "valid" in df_collected.columns
    assert "count" in df_collected.columns
    assert df_collected.height == 3


# --- Tests for CSV with JSON column normalization ---
@pytest.fixture
def normalized_json_col_lf(sample_csv_with_json_path: Path) -> pl.LazyFrame:
    fs = FileSource(
        alias="f_json_col",
        path=str(sample_csv_with_json_path),
        json_columns_to_normalize=["attributes"],
    )
    ds_config = DataSourceDefinition(name="norm_ds", files=[fs])
    return build_dataset(ds_config)


def test_build_csv_normalize_json_col_schema(normalized_json_col_lf: pl.LazyFrame):
    final_schema = normalized_json_col_lf.collect_schema()
    final_cols = final_schema.names()
    assert "record_id" in final_cols
    assert "other_data" in final_cols
    assert "color" in final_cols
    assert "size" in final_cols
    assert "extra" in final_cols
    assert "attributes" not in final_cols


def test_build_csv_normalize_json_col_data(normalized_json_col_lf: pl.LazyFrame):
    collected_df = normalized_json_col_lf.sort("record_id").collect()
    row1 = collected_df.filter(pl.col("record_id") == "R1")
    assert row1["color"][0] == "red"
    assert row1["size"][0] == 10
    assert row1["extra"][0] is None
    row2 = collected_df.filter(pl.col("record_id") == "R2")
    assert row2["color"][0] == "blue"
    assert row2["size"][0] == 5
    assert row2["extra"][0] is True
    row3 = collected_df.filter(pl.col("record_id") == "R3")
    assert row3["extra"][0] is None
