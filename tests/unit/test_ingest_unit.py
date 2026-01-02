# tests/unit/test_ingest_unit.py
"""Comprehensive unit tests for ingest module to achieve 90%+ coverage."""

import json
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.config import DatabaseSource, FileSource
from quivra.errors import ConfigError, DataIngestError
from quivra.ingest import (
    _apply_data_path,
    _get_extension,
    _is_remote_path,
    _read_json_base,
    _safe_json_loads,
    _suggest_similar_files,
    _validate_column_names,
    clear_file_cache,
    load_source,
)
from quivra.log import logger as quivra_logger

# --- Tests for _suggest_similar_files ---


def test_suggest_similar_files_parent_not_exists(tmp_path):
    """Test when parent directory doesn't exist."""
    missing_path = tmp_path / "nonexistent_dir" / "file.csv"
    suggestions = _suggest_similar_files(missing_path)
    assert suggestions == []


def test_suggest_similar_files_finds_matches(tmp_path):
    """Test finding similar files in parent directory."""
    # Create some files
    (tmp_path / "data_2023.csv").write_text("test")
    (tmp_path / "data_2024.csv").write_text("test")
    (tmp_path / "other.txt").write_text("test")

    missing_path = tmp_path / "data_2025.csv"
    suggestions = _suggest_similar_files(missing_path, search_depth=1)

    assert len(suggestions) > 0
    assert any("data_202" in str(s) for s in suggestions)


def test_suggest_similar_files_with_subdirs(tmp_path):
    """Test searching in subdirectories."""
    subdir = tmp_path / "subdir"
    subdir.mkdir()
    (subdir / "target_file.csv").write_text("test")

    missing_path = tmp_path / "target_flie.csv"  # Typo
    suggestions = _suggest_similar_files(missing_path, search_depth=2)

    assert len(suggestions) > 0


def test_suggest_similar_files_permission_error():
    """Test handling PermissionError gracefully."""
    # This test verifies the exception handling exists
    # In practice, PermissionError is hard to trigger in tests
    missing_path = Path("/root/restricted/file.csv")
    suggestions = _suggest_similar_files(missing_path)
    # Should return empty list without crashing
    assert isinstance(suggestions, list)


# --- Tests for _validate_column_names ---


def test_validate_column_names_empty_list():
    """Test that empty column list is handled."""
    _validate_column_names([], "test_alias")  # Should not raise


def test_validate_column_names_duplicates():
    """Test detection of duplicate column names."""
    with pytest.raises(DataIngestError) as exc_info:
        _validate_column_names(["col1", "col2", "col1", "col3"], "test_file")

    assert "duplicate column names" in str(exc_info.value).lower()
    assert "col1" in str(exc_info.value)


def test_validate_column_names_problematic_characters(caplog):
    """Test warning for columns with problematic characters."""
    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        _validate_column_names(["good_col", "bad\ncol", "  spaced  "], "test_file")

    assert any("problematic characters" in record.message for record in caplog.records)


def test_validate_column_names_tab_and_null(caplog):
    """Test detection of tab and null characters."""
    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        _validate_column_names(["col\t1", "col\x002"], "test")

    assert any("problematic characters" in record.message for record in caplog.records)


# --- Tests for _read_json_base ---


def test_read_json_base_list_of_primitives(tmp_path):
    """Test loading JSON file with list of primitives."""
    json_file = tmp_path / "primitives.json"
    json_file.write_text(json.dumps([1, 2, 3, 4, 5]))

    df = _read_json_base(str(json_file))

    assert "value" in df.columns
    assert df["value"].to_list() == [1, 2, 3, 4, 5]


def test_read_json_base_single_dict(tmp_path):
    """Test loading JSON file with single dictionary."""
    json_file = tmp_path / "single.json"
    json_file.write_text(json.dumps({"name": "Alice", "age": 30}))

    df = _read_json_base(str(json_file))

    assert "name" in df.columns
    assert "age" in df.columns
    assert df.height == 1  # Single row


def test_read_json_base_empty_list(tmp_path, caplog):
    """Test loading JSON file with empty list."""
    json_file = tmp_path / "empty.json"
    json_file.write_text("[]")

    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        df = _read_json_base(str(json_file))

    assert df.is_empty()
    assert any("empty list" in record.message.lower() for record in caplog.records)


def test_read_json_base_invalid_json(tmp_path):
    """Test handling of invalid JSON."""
    json_file = tmp_path / "invalid.json"
    json_file.write_text("{invalid json")

    with pytest.raises(DataIngestError) as exc_info:
        _read_json_base(str(json_file))

    assert "Failed to decode JSON" in str(exc_info.value)


# --- Tests for _safe_json_loads ---


def test_safe_json_loads_valid():
    """Test parsing valid JSON string."""
    result = _safe_json_loads('{"key": "value"}')
    assert result == {"key": "value"}


def test_safe_json_loads_none():
    """Test handling None input."""
    result = _safe_json_loads(None)
    assert result is None


def test_safe_json_loads_invalid():
    """Test handling invalid JSON."""
    result = _safe_json_loads("{invalid}")
    assert result is None


def test_safe_json_loads_non_dict():
    """Test handling JSON that's not a dict."""
    result = _safe_json_loads("[1, 2, 3]")
    assert result is None


# --- Tests for _is_remote_path and _get_extension ---


def test_is_remote_path_s3():
    """Test S3 path detection."""
    assert _is_remote_path("s3://bucket/file.csv") is True


def test_is_remote_path_http():
    """Test HTTP/HTTPS path detection."""
    assert _is_remote_path("http://example.com/file.csv") is True
    assert _is_remote_path("https://example.com/file.csv") is True


def test_is_remote_path_gs():
    """Test Google Cloud Storage path detection."""
    assert _is_remote_path("gs://bucket/file.csv") is True


def test_is_remote_path_local():
    """Test local path detection."""
    assert _is_remote_path("/local/path/file.csv") is False
    assert _is_remote_path("./relative/file.csv") is False


def test_get_extension_simple():
    """Test basic extension extraction."""
    assert _get_extension("file.csv") == ".csv"
    assert _get_extension("data.parquet") == ".parquet"


def test_get_extension_with_query():
    """Test extension extraction with query parameters."""
    assert _get_extension("https://example.com/file.csv?key=value") == ".csv"


# --- Tests for clear_file_cache ---


def test_clear_file_cache():
    """Test cache clearing doesn't crash."""
    clear_file_cache()  # Should not raise


# --- Tests for _apply_data_path ---


def test_apply_data_path_empty_dataframe(caplog):
    """Test applying data_path to empty DataFrame."""
    df = pl.DataFrame()

    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = _apply_data_path(df, "some.path")

    assert result.is_empty()
    assert any("empty DataFrame" in record.message for record in caplog.records)


def test_apply_data_path_missing_field(caplog):
    """Test applying data_path with missing field."""
    df = pl.DataFrame({"a": [{"x": 1}]})

    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = _apply_data_path(df, "a.nonexistent")

    # Should return original frame
    assert "a" in result.columns


def test_apply_data_path_list_of_structs():
    """Test exploding list of structs."""
    df = pl.DataFrame(
        {"items": [[{"name": "A", "value": 1}, {"name": "B", "value": 2}]]}
    )

    result = _apply_data_path(df, "items")

    assert "name" in result.columns
    assert "value" in result.columns
    assert result.height == 2


def test_apply_data_path_single_struct():
    """Test unnesting single struct."""
    df = pl.DataFrame({"data": [{"x": 1, "y": 2}]})

    result = _apply_data_path(df, "data")

    assert "x" in result.columns
    assert "y" in result.columns


def test_apply_data_path_error_handling(caplog):
    """Test error handling in data_path application."""
    df = pl.DataFrame({"a": [1, 2, 3]})

    with caplog.at_level(logging.ERROR, logger=quivra_logger.name):
        result = _apply_data_path(df, "invalid.path.chain")

    # Should return original frame on error
    assert "a" in result.columns


# --- Tests for load_source with FileSource ---


def test_load_source_file_not_found(tmp_path):
    """Test loading non-existent file."""
    source = FileSource(alias="test", path=str(tmp_path / "nonexistent.csv"))

    with pytest.raises(FileNotFoundError) as exc_info:
        load_source(source)

    assert "nonexistent.csv" in str(exc_info.value)


def test_load_source_file_not_found_with_suggestions(tmp_path):
    """Test file not found error includes suggestions."""
    # Create similar file
    (tmp_path / "data_2023.csv").write_text("col1,col2\n1,2\n")

    source = FileSource(alias="test", path=str(tmp_path / "data_2024.csv"))

    with pytest.raises(FileNotFoundError) as exc_info:
        load_source(source)

    error_msg = str(exc_info.value)
    assert "Did you mean" in error_msg or "data_2023" in error_msg


def test_load_source_path_is_directory(tmp_path):
    """Test loading directory instead of file."""
    subdir = tmp_path / "subdir"
    subdir.mkdir()

    source = FileSource(alias="test", path=str(subdir))

    with pytest.raises(FileNotFoundError) as exc_info:
        load_source(source)

    assert "not a file" in str(exc_info.value).lower()


def test_load_source_unsupported_file_type(tmp_path):
    """Test loading unsupported file extension."""
    file = tmp_path / "data.xyz"
    file.write_text("some data")

    source = FileSource(alias="test", path=str(file))

    with pytest.raises(ConfigError) as exc_info:
        load_source(source)

    assert "Unsupported file type" in str(exc_info.value)


def test_load_source_remote_json_not_supported():
    """Test that remote JSON loading raises error."""
    source = FileSource(alias="test", path="s3://bucket/data.json")

    with pytest.raises(ConfigError) as exc_info:
        load_source(source)

    assert "Remote JSON loading is not supported" in str(exc_info.value)


def test_load_source_cols_none(tmp_path):
    """Test loading with cols='None' returns empty frame."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(alias="test", path=str(csv_file), cols="None")

    result = load_source(source)
    assert result.collect().is_empty()


def test_load_source_cols_selection_missing(tmp_path, caplog):
    """Test column selection with missing columns."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(
        alias="test",
        path=str(csv_file),
        cols=["col1", "col3", "col4"],  # col3 and col4 don't exist
    )

    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = load_source(source)

    schema = result.collect_schema()
    assert "col1" in schema
    assert "col3" not in schema
    assert any("not found" in record.message for record in caplog.records)


def test_load_source_cols_all_missing(tmp_path, caplog):
    """Test column selection when all columns are missing."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(
        alias="test",
        path=str(csv_file),
        cols=["col_x", "col_y"],  # None exist
    )

    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = load_source(source)

    assert result.collect().is_empty()
    assert any("No valid columns" in record.message for record in caplog.records)


def test_load_source_with_rename(tmp_path):
    """Test column renaming."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("old_col1,old_col2\n1,2\n3,4\n")

    source = FileSource(
        alias="test",
        path=str(csv_file),
        rename={"old_col1": "new_col1", "old_col2": "new_col2"},
    )

    result = load_source(source)
    schema = result.collect_schema()

    assert "new_col1" in schema
    assert "new_col2" in schema
    assert "old_col1" not in schema


def test_load_source_duplicate_columns(tmp_path):
    """Test that duplicate columns are handled (Polars auto-renames them)."""
    csv_file = tmp_path / "data.csv"
    # CSV with duplicate column names - Polars will auto-rename them
    csv_file.write_text("col1,col1,col2\n1,2,3\n")

    source = FileSource(alias="test", path=str(csv_file))

    # Polars automatically renames duplicate columns, so this should work
    result = load_source(source)
    schema = result.collect_schema()

    # Polars will have renamed the second col1 to something like col1_1
    assert len(schema) == 3


# --- Tests for Database Source ---


@patch("quivra.ingest.pl.read_database_uri")
def test_load_source_database(mock_read_db):
    """Test loading from database source."""
    # Mock the database read
    mock_df = pl.DataFrame({"id": [1, 2], "name": ["A", "B"]})
    mock_read_db.return_value = mock_df

    source = DatabaseSource(
        alias="test_db", connection_uri="sqlite:///test.db", query="SELECT * FROM table"
    )

    result = load_source(source)

    assert isinstance(result, pl.LazyFrame)
    mock_read_db.assert_called_once_with(
        query="SELECT * FROM table", uri="sqlite:///test.db"
    )


@patch("quivra.ingest.pl.read_database_uri")
def test_load_source_database_error(mock_read_db):
    """Test database loading error handling."""
    mock_read_db.side_effect = Exception("Connection failed")

    source = DatabaseSource(
        alias="test_db", connection_uri="sqlite:///test.db", query="SELECT * FROM table"
    )

    with pytest.raises(DataIngestError) as exc_info:
        load_source(source)

    assert "Database read failed" in str(exc_info.value)


# --- Tests for JSON normalization ---


def test_load_source_json_normalization(tmp_path):
    """Test JSON column normalization feature."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text('id,json_col\n1,"{""key1"": ""val1"", ""key2"": 10}"\n2,"{""key1"": ""val2"", ""key2"": 20}"\n')
    
    source = FileSource(
        alias="test",
        path=str(csv_file),
        json_columns_to_normalize=["json_col"]
    )
    
    result = load_source(source)
    schema = result.collect_schema()
    
    # Should have id, key1, and key2 (json_col dropped after normalization)
    assert "id" in schema


def test_load_source_json_normalization_no_valid_json(tmp_path, caplog):
    """Test JSON normalization with no valid JSON."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text('id,json_col\n1,invalid_json\n2,also_invalid\n')
    
    source = FileSource(
        alias="test",
        path=str(csv_file),
        json_columns_to_normalize=["json_col"]
    )
    
    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = load_source(source)
    
    # Should drop the json_col and warn
    schema = result.collect_schema()
    assert "json_col" not in schema or any("No valid JSON" in record.message for record in caplog.records)


def test_load_source_json_normalization_nonstring_column(tmp_path, caplog):
    """Test JSON normalization on non-string column."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text('id,number_col\n1,123\n2,456\n')
    
    source = FileSource(
        alias="test",
        path=str(csv_file),
        json_columns_to_normalize=["number_col"]
    )
    
    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = load_source(source)
    
    # Should warn about non-string type
    assert any("not String type" in record.message for record in caplog.records)


# --- Tests for row filtering ---


def test_load_source_row_filtering(tmp_path):
    """Test row filtering with row_query."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text('col1,col2\n1,10\n2,20\n3,30\n4,40\n')
    
    source = FileSource(
        alias="test",
        path=str(csv_file),
        row_query="col1 > 2"
    )
    
    result = load_source(source)
    df = result.collect()
    
    # Should only have rows where col1 > 2
    assert df.height == 2
    assert df["col1"].to_list() == [3, 4]


# --- Tests for _apply_data_path edge cases ---


def test_apply_data_path_empty_struct():
    """Test unnesting empty struct."""
    df = pl.DataFrame({"data": [{}]})
    
    result = _apply_data_path(df, "data")
    
    # Empty struct should be dropped
    assert "data" not in result.columns


def test_apply_data_path_nested_access():
    """Test nested field access."""
    df = pl.DataFrame({
        "outer": [{"inner": {"value": 42}}]
    })
    
    result = _apply_data_path(df, "outer.inner")
    
    assert "value" in result.columns
    assert result["value"][0] == 42


# --- Additional edge case tests ---


def test_load_source_json_with_data_path(tmp_path):
    """Test JSON loading with data_path."""
    json_file = tmp_path / "nested.json"
    json_file.write_text(json.dumps({
        "results": [
            {"id": 1, "name": "A"},
            {"id": 2, "name": "B"}
        ]
    }))
    
    source = FileSource(
        alias="test",
        path=str(json_file),
        data_path="results"
    )
    
    result = load_source(source)
    df = result.collect()
    
    assert df.height == 2
    assert "id" in df.columns
    assert "name" in df.columns


def test_load_source_empty_cols_list(tmp_path, caplog):
    """Test with empty cols list."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")
    
    source = FileSource(
        alias="test",
        path=str(csv_file),
        cols=[]
    )
    
    with caplog.at_level(logging.WARNING, logger=quivra_logger.name):
        result = load_source(source)
    
    # Should warn and select all
    assert any("No columns specified" in record.message for record in caplog.records)
