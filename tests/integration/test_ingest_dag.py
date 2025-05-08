# tests/integration/test_ingest_dag.py
from pathlib import Path

import polars as pl
import pytest
from polars.testing import assert_frame_equal

from quivra.config import Dataset, FileSpec, JoinRule
from quivra.dag import build_dataset
from quivra.errors import DataIngestError, DataJoinError


# --- Basic Tests (Unchanged) ---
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
    expected_df = pl.DataFrame({"id": [2, 3, 4], "VALUE_ONE": [12, 100, 105]})
    assert_frame_equal(
        lf.sort("id").collect(), expected_df.sort("id"), check_dtypes=False
    )  # Allow dtype mismatch if needed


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
    assert "name" in final_cols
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


# --- Nested JSON Tests (Unchanged) ---
def test_build_nested_json_data_path(sample_nested_json_path: Path):
    fs = FileSpec(
        alias="f_nested", path=str(sample_nested_json_path), data_path="results"
    )
    ds_config = Dataset(name="nested_ds", files=[fs])
    lf = build_dataset(ds_config)
    final_cols = lf.collect_schema().names()
    assert "item_id" in final_cols
    assert "score" in final_cols
    assert "details" in final_cols  # Still a struct column
    assert lf.collect().height == 3


def test_build_nested_json_data_path_unnest(sample_nested_json_path: Path):
    fs = FileSpec(
        alias="f_nested", path=str(sample_nested_json_path), data_path="results"
    )
    ds_config = Dataset(name="nested_ds", files=[fs])
    lf = build_dataset(ds_config).unnest("details")  # Apply unnest after building
    df_collected = lf.collect()
    assert "item_id" in df_collected.columns
    assert "score" in df_collected.columns
    assert "valid" in df_collected.columns  # Unnested field
    assert "count" in df_collected.columns  # Unnested field
    assert df_collected.height == 3


# --- Tests for CSV with JSON column normalization ---


@pytest.fixture
def normalized_json_col_lf(sample_csv_with_json_path: Path) -> pl.LazyFrame:
    """Helper fixture to build the dataset for normalization tests."""
    fs = FileSpec(
        alias="f_json_col",
        path=str(sample_csv_with_json_path),
        json_columns_to_normalize=["attributes"],
    )
    ds_config = Dataset(name="norm_ds", files=[fs])
    return build_dataset(ds_config)


def test_build_csv_normalize_json_col_schema(normalized_json_col_lf: pl.LazyFrame):
    """Tests if all expected columns exist after normalization (union schema)."""
    final_schema = normalized_json_col_lf.collect_schema()
    final_cols = final_schema.names()
    print(f"Schema after normalization: {final_schema}")

    assert "record_id" in final_cols
    assert "other_data" in final_cols
    # Check for normalized columns (union of keys from all JSONs)
    assert "color" in final_cols
    assert "size" in final_cols
    assert "extra" in final_cols  # This should now pass
    # Verify original 'attributes' column is dropped
    assert "attributes" not in final_cols


def test_build_csv_normalize_json_col_data(normalized_json_col_lf: pl.LazyFrame):
    """Tests the correctness of the data after normalization."""
    # Collect and sort for consistent checking
    collected_df = normalized_json_col_lf.sort("record_id").collect()
    print(f"Data after normalization:\n{collected_df}")

    # Row 1 (R1: {"color": "red", "size": 10})
    row1 = collected_df.filter(pl.col("record_id") == "R1")
    assert row1.shape[0] == 1, "Should find exactly one row for R1"
    assert row1["other_data"][0] == 100
    assert row1["color"][0] == "red"
    assert row1["size"][0] == 10
    assert row1["extra"][0] is None  # 'extra' key was missing in this JSON

    # Row 2 (R2: {"color": "blue", "size": 5, "extra": true})
    row2 = collected_df.filter(pl.col("record_id") == "R2")
    assert row2.shape[0] == 1, "Should find exactly one row for R2"
    assert row2["other_data"][0] == 200
    assert row2["color"][0] == "blue"
    assert row2["size"][0] == 5
    assert row2["extra"][0] is True  # 'extra' key was present and true

    # Row 3 (R3: {"color": "red", "size": 12})
    row3 = collected_df.filter(pl.col("record_id") == "R3")
    assert row3.shape[0] == 1, "Should find exactly one row for R3"
    assert row3["other_data"][0] == 150
    assert row3["color"][0] == "red"
    assert row3["size"][0] == 12
    assert row3["extra"][0] is None  # 'extra' key was missing in this JSON
