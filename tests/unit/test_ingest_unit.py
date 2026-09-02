# tests/unit/test_ingest_unit.py
"""Comprehensive unit tests for ingest module to achieve 90%+ coverage."""

import json
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.config import DatabaseSource, FileSource
from heldtospec.errors import ConfigError, DataIngestError
from heldtospec.ingest import clear_file_cache, load_source
from heldtospec.ingest.core import (
    _load_initial_frame,
    _normalize_json_columns,
    _select_requested_columns,
    _validate_file_source_path,
)
from heldtospec.ingest.json import _read_json_base
from heldtospec.ingest.utils import (
    _apply_data_path,
    _get_extension,
    _is_remote_path,
    _safe_json_loads,
    _suggest_similar_files,
    _validate_column_names,
)


@pytest.fixture(autouse=True)
def clear_cache():
    clear_file_cache()
    yield
    clear_file_cache()


from heldtospec.log import logger as heldtospec_logger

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
    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        _validate_column_names(["good_col", "bad\ncol", "  spaced  "], "test_file")

    assert any("problematic characters" in record.message for record in caplog.records)


def test_validate_column_names_tab_and_null(caplog):
    """Test detection of tab and null characters."""
    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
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

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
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

    with caplog.at_level(logging.WARNING, logger=heldtospec_logger.name):
        result = _apply_data_path(df, "some.path")

    assert result.is_empty()
    assert any("empty DataFrame" in record.message for record in caplog.records)


def test_apply_data_path_missing_field():
    """A field that is not there stops the load.

    ASSERTED THE DEFECT: it checked that the original frame came back, which
    is what let a typo'd data_path silently change the shape being checked
    while the run still exited 0.
    """
    df = pl.DataFrame({"a": [{"x": 1}]})

    with pytest.raises(DataIngestError, match="a.nonexistent"):
        _apply_data_path(df, "a.nonexistent")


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


def test_apply_data_path_error_handling():
    """An unnavigable chain stops the load, and names what was available.

    ASSERTED THE DEFECT, same as above.
    """
    df = pl.DataFrame({"a": [1, 2, 3]})

    with pytest.raises(DataIngestError) as exc:
        _apply_data_path(df, "invalid.path.chain")
    assert "invalid.path.chain" in str(exc.value)
    assert "a" in str(exc.value)  # names the columns that do exist


# --- Tests for load_source with FileSource ---


def test_load_source_file_not_found(tmp_path):
    """Test loading non-existent file."""
    source = FileSource(alias="test", path=str(tmp_path / "nonexistent.csv"))

    with pytest.raises(FileNotFoundError) as exc_info:
        load_source(source)

    assert "nonexistent.csv" in str(exc_info.value)


def test_load_source_file_not_found_with_suggestions(tmp_path):
    """A near-miss filename is offered back to the user.

    The suggestions live in `error.guidance`, not in the message. Three layers
    log this exception as it propagates, so anything folded into the message is
    repeated by each of them; advice on how to fix a failure belongs beside the
    other advice, which the CLI renders once in the error panel.
    """
    # Create similar file
    (tmp_path / "data_2023.csv").write_text("col1,col2\n1,2\n")

    source = FileSource(alias="test", path=str(tmp_path / "data_2024.csv"))

    with pytest.raises(FileNotFoundError) as exc_info:
        load_source(source)

    guidance = exc_info.value.guidance
    assert "Did you mean" in guidance and "data_2023" in guidance, guidance
    assert "\n" not in exc_info.value.message, exc_info.value.message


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
    file = tmp_path / "data.unsupported_ext_12345"
    file.write_text("some data")

    source = FileSource(alias="test", path=str(file))

    with pytest.raises(ConfigError) as exc_info:
        load_source(source)

    assert "Unsupported file type" in str(exc_info.value)


def test_load_source_remote_json_s3_missing_dependency():
    """Test that remote JSON loading attempts to load and fails if dependency missing."""
    source = FileSource(alias="test", path="s3://bucket/data.json")

    # Since s3fs is not installed in the test env (or mocked here), it should raise RemoteSourceError
    from heldtospec.errors import RemoteSourceError

    with pytest.raises(RemoteSourceError) as exc_info:
        load_source(source)

    # The error message varies: "Install s3fs" when s3fs is missing,
    # or a credentials/connection error when s3fs is installed but AWS creds absent.
    # In all cases a RemoteSourceError should be raised (already asserted above).
    assert (
        "Install s3fs" in str(exc_info.value)
        or "Error loading remote JSON" in str(exc_info.value)
        or "Error processing remote JSON" in str(exc_info.value)
    )


def test_load_source_cols_none(tmp_path):
    """Test loading with cols='None' returns empty frame."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(alias="test", path=str(csv_file), cols="None")

    result = load_source(source)
    assert result.collect().is_empty()


def test_load_source_cols_selection_missing(tmp_path):
    """A requested column that does not exist is an error, not a warning.

    This test ASSERTED THE DEFECT: it checked that `col3` was dropped, a
    warning logged, and loading continued. `cols` is an explicit request, and
    quietly honouring part of it is the failure heldtospec exists to catch - a
    column renamed upstream produced a WARNING and a green run:

        WARNING Alias 'main': Specified columns not found: {'revenue'}.
                Selecting available: ['id', 'amount']
        columns actually checked: ['amount', 'id']
        exit code: 0 | passed: True

    so the very drift the tool is pointed at was the drift that silenced it,
    and `validate_config` was silent about it too. Tolerating partial failures
    deliberately is what `degradation.continue_on_error` is for.
    """
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(
        alias="test",
        path=str(csv_file),
        cols=["col1", "col3", "col4"],  # col3 and col4 don't exist
    )

    with pytest.raises(DataIngestError) as exc:
        load_source(source)

    message = str(exc.value)
    assert "col3" in message and "col4" in message
    assert "col1" not in message.split("Available:")[0]  # not blamed
    assert "Available: col1, col2" in message


def test_load_source_cols_selection_all_present(tmp_path):
    """The risk of the change above is rejecting requests that were fine."""
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(alias="test", path=str(csv_file), cols=["col1"])
    schema = load_source(source).collect_schema()
    assert list(schema.names()) == ["col1"]


def test_load_source_cols_all_missing(tmp_path):
    """Also ASSERTED THE DEFECT, and the worse half of it.

    When no requested column existed, the loader returned an empty LazyFrame
    with a warning - a whole dataset silently empty, and every metric on it
    computed against nothing.
    """
    csv_file = tmp_path / "data.csv"
    csv_file.write_text("col1,col2\n1,2\n3,4\n")

    source = FileSource(
        alias="test",
        path=str(csv_file),
        cols=["col_x", "col_y"],  # None exist
    )

    with pytest.raises(DataIngestError, match="not present"):
        load_source(source)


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


@patch("polars.read_database_uri")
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


@patch("polars.read_database_uri")
def test_load_source_database_error(mock_read_db):
    """Test database loading error handling."""
    mock_read_db.side_effect = Exception("Connection failed")

    source = DatabaseSource(
        alias="test_db", connection_uri="sqlite:///test.db", query="SELECT * FROM table"
    )

    with pytest.raises(DataIngestError) as exc_info:
        load_source(source)

    assert "Database read failed" in str(exc_info.value)


def test_local_glob_path_defers_existence_validation(caplog):
    source = FileSource(alias="glob", path="missing-*.csv")
    caplog.set_level(logging.DEBUG, logger="heldtospec")

    _validate_file_source_path(source)

    assert "glob wildcards" in caplog.text


def test_initial_load_checks_cancellation_inside_retry_boundary():
    source = FileSource(alias="source", path="data.csv")
    plugin = MagicMock()
    plugin.load.return_value = pl.DataFrame({"value": [1]}).lazy()
    cancellation = MagicMock()
    retry_policy = MagicMock()

    with patch(
        "heldtospec.ingest.core.execute_with_retry",
        side_effect=lambda operation, _policy, **_kwargs: operation(),
    ) as retry:
        frame = _load_initial_frame(source, plugin, cancellation, retry_policy)

    assert frame.collect().to_dicts() == [{"value": 1}]
    cancellation.raise_if_cancelled.assert_called_once_with()
    retry.assert_called_once()


def test_empty_explicit_column_list_falls_back_to_all_columns(caplog):
    source = FileSource.model_construct(alias="source", path="data.csv", cols=[])
    frame = pl.DataFrame({"value": [1]}).lazy()

    assert _select_requested_columns(frame, source, frame.collect_schema()) is frame
    assert "No columns specified" in caplog.text


def test_json_normalization_rejects_empty_frames_and_skips_unusable_columns(caplog):
    empty_source = FileSource(
        alias="source", path="data.csv", json_columns_to_normalize=["payload"]
    )
    with pytest.raises(DataIngestError, match="has no columns"):
        _normalize_json_columns(pl.LazyFrame(), empty_source)

    frame = pl.DataFrame({"id": [1], "amount": [2]}).lazy()
    assert _normalize_json_columns(frame, empty_source) is frame
    assert "not found" in caplog.text


def test_json_normalization_drops_invalid_json_payload_columns(caplog):
    source = FileSource(
        alias="source", path="data.csv", json_columns_to_normalize=["payload"]
    )
    frame = pl.DataFrame({"id": [1], "payload": ["not json"]}).lazy()

    result = _normalize_json_columns(frame, source).collect()

    assert result.columns == ["id"]
    assert "No valid JSON objects" in caplog.text


@pytest.mark.parametrize("drop_fails", [False, True])
def test_json_normalization_recovers_from_collection_errors(drop_fails):
    source = FileSource(
        alias="source", path="data.csv", json_columns_to_normalize=["payload"]
    )
    frame = MagicMock(spec=pl.LazyFrame)
    frame.collect_schema.return_value = pl.Schema(
        {"id": pl.Int64, "payload": pl.String}
    )
    frame.select.return_value.collect.side_effect = RuntimeError("decode failed")
    fallback = MagicMock(spec=pl.LazyFrame)
    if drop_fails:
        frame.drop.side_effect = RuntimeError("drop failed")
    else:
        frame.drop.return_value = fallback

    result = _normalize_json_columns(frame, source)

    assert result is (frame if drop_fails else fallback)
