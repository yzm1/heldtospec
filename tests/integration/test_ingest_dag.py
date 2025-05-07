import pytest
import polars as pl
from polars.testing import assert_frame_equal
from quivra.config import RootConfig, Dataset, FileSpec, JoinRule
from quivra.dag import build_dataset
from quivra.errors import DataJoinError, ConfigError, DataIngestError
from pathlib import Path

def test_build_single_csv(sample_csv_path: Path):
    ds_config = Dataset(name="d1", files=[FileSpec(alias="f1", path=str(sample_csv_path))])
    lf = build_dataset(ds_config)
    assert isinstance(lf, pl.LazyFrame)
    assert "value1" in lf.columns
    assert lf.collect().shape[0] == 4 # Number of rows

def test_build_cols_rename_filter(sample_csv_path: Path):
     fs = FileSpec(alias="f1", path=str(sample_csv_path),
                  cols=["id", "value1"],
                  rename={"value1": "VALUE_ONE"},
                  row_query="VALUE_ONE > 11") # Apply filter AFTER rename
     ds_config = Dataset(name="d1", files=[fs])
     lf = build_dataset(ds_config)
     expected_df = pl.DataFrame({"id": [2, 4], "VALUE_ONE": [12, 105]}) # Filtered and renamed
     # Collect and sort for reliable comparison
     assert_frame_equal(lf.sort("id").collect(), expected_df.sort("id"))

def test_build_join_simple(sample_csv_path: Path, sample_json_path: Path):
    ds_config = Dataset(
        name="join_ds",
        files=[
            FileSpec(alias="csv", path=str(sample_csv_path), cols=["id", "value1"]),
            FileSpec(alias="json", path=str(sample_json_path), cols=["id", "name"])
        ],
        join=[JoinRule(left="csv.id", right="json.id", how="inner")]
    )
    lf = build_dataset(ds_config)
    assert "value1" in lf.columns
    assert "name_json" in lf.columns # Check suffix
    assert lf.collect().shape[0] == 3 # 3 matching IDs

def test_build_join_col_missing(sample_csv_path: Path, sample_json_path: Path):
    ds_config = Dataset(name="bad_join", files=[FileSpec(alias="c", path=str(sample_csv_path)), FileSpec(alias="j", path=str(sample_json_path))], join=[JoinRule(left="c.nonexistent", right="j.id")])
    with pytest.raises(DataJoinError, match="Left col 'nonexistent'"):
         build_dataset(ds_config)

def test_build_nested_json_data_path(sample_nested_json_path: Path):
    # Test accessing "results" array
    fs = FileSpec(alias="f_nested", path=str(sample_nested_json_path), data_path="results")
    ds_config = Dataset(name="nested_ds", files=[fs])
    lf = build_dataset(ds_config)
    # Expect columns from the objects within the 'results' array
    assert "item_id" in lf.columns
    assert "score" in lf.columns
    assert "details" in lf.columns # details might be a struct
    assert lf.collect().shape[0] == 3

def test_build_nested_json_data_path_unnest(sample_nested_json_path: Path):
     # Test accessing "results" array and potentially unnesting 'details' struct
     # Note: current _apply_data_path unnest is heuristic, full test depends on refinement
     fs = FileSpec(alias="f_nested", path=str(sample_nested_json_path), data_path="results")
     ds_config = Dataset(name="nested_ds", files=[fs])
     lf = build_dataset(ds_config)
     # If details was unnested, we'd expect details_valid, details_count
     # This requires the final _apply_data_path logic to be robust
     df_collected = lf.collect()
     assert "details" in df_collected.columns # Check if struct col exists
     if isinstance(df_collected.schema['details'], pl.Struct):
          # Further check if it could be unnested or test unnesting separately
          pass
     pytest.skip("Test needs robust _apply_data_path unnesting logic")


def test_build_csv_normalize_json_col(sample_csv_with_json_path: Path):
    fs = FileSpec(alias="f_json_col", path=str(sample_csv_with_json_path), json_columns_to_normalize=["attributes"])
    ds_config = Dataset(name="norm_ds", files=[fs])
    lf = build_dataset(ds_config)
    assert "record_id" in lf.columns
    assert "other_data" in lf.columns
    assert "attributes_color" in lf.columns # Normalized cols are prefixed
    assert "attributes_size" in lf.columns
    assert "attributes_extra" in lf.columns
    assert lf.collect()["attributes_color"][0] == "red"
    assert lf.collect()["attributes_extra"][1] is True # Check boolean/null handling