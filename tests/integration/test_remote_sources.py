"""
Integration tests for remote data source loading (HTTP, HTTPS, S3, etc.).

Uses pytest-mock to mock HTTP requests and fsspec operations.
"""

from unittest.mock import MagicMock, Mock, mock_open, patch

import polars as pl
import pytest

from src.quivra.config import FileSource
from src.quivra.errors import DataIngestError, RemoteSourceError
from src.quivra.ingest import clear_file_cache, load_source


@pytest.fixture(autouse=True)
def clear_ingest_cache():
    """Clear the schema cache before and after each test to prevent cross-test pollution."""
    clear_file_cache()

    # Disable schema cache for integration tests
    from src.quivra.schema_cache import SCHEMA_CACHE

    old_enabled = SCHEMA_CACHE.enabled
    SCHEMA_CACHE.enabled = False

    yield

    SCHEMA_CACHE.enabled = old_enabled
    clear_file_cache()


class TestRemoteCSVLoading:
    """Tests for loading CSV files from remote HTTP/HTTPS sources."""

    def test_http_csv_basic(self, mocker):
        """Test loading a basic CSV file from HTTP URL."""
        # Mock Polars scan_csv to return a test LazyFrame
        csv_data = pl.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
        mock_lazy = csv_data.lazy()

        mock_scan_csv = mocker.patch("polars.scan_csv", return_value=mock_lazy)

        fs = FileSource(alias="test_http", path="http://example.com/data.csv")
        result = load_source(fs)

        # Verify scan_csv was called with the remote path
        mock_scan_csv.assert_called_once()
        assert "http://example.com/data.csv" in str(mock_scan_csv.call_args)

        # Verify result is a LazyFrame
        assert isinstance(result, pl.LazyFrame)
        df = result.collect()
        assert df.shape == (3, 2)
        assert df.columns == ["col1", "col2"]

    def test_https_csv_with_query_params(self, mocker):
        """Test loading CSV from HTTPS URL with query parameters."""
        csv_data = pl.DataFrame({"name": ["alice", "bob"], "value": [100, 200]})
        mock_lazy = csv_data.lazy()

        mock_scan_csv = mocker.patch("polars.scan_csv", return_value=mock_lazy)

        url = "https://api.example.com/data.csv?token=secret123&format=csv"
        fs = FileSource(alias="api_data", path=url)
        result = load_source(fs)

        # Verify the full URL (including query params) is passed to scan_csv
        mock_scan_csv.assert_called_once()
        assert url in str(mock_scan_csv.call_args)

        df = result.collect()
        assert df.shape == (2, 2)
        assert "name" in df.columns

    def test_http_csv_with_select(self, mocker):
        """Test loading remote CSV with column selection."""
        csv_data = pl.DataFrame({"a": [1, 2], "b": [3, 4], "c": [5, 6], "d": [7, 8]})
        mock_lazy = csv_data.lazy()

        mocker.patch("polars.scan_csv", return_value=mock_lazy)

        fs = FileSource(
            alias="selected", path="http://example.com/select.csv", cols=["a", "c"]
        )
        result = load_source(fs)
        df = result.collect()

        # After selection, only a and c should remain
        assert df.columns == ["a", "c"]
        assert df.shape == (2, 2)

    def test_http_csv_with_rename(self, mocker):
        """Test loading remote CSV with column renaming."""
        csv_data = pl.DataFrame({"old_name": [1, 2], "another_col": [3, 4]})
        mock_lazy = csv_data.lazy()

        mocker.patch("polars.scan_csv", return_value=mock_lazy)

        fs = FileSource(
            alias="renamed",
            path="http://example.com/rename.csv",
            rename={"old_name": "new_name"},
        )
        result = load_source(fs)
        df = result.collect()

        assert "new_name" in df.columns
        assert "old_name" not in df.columns
        assert df["new_name"].to_list() == [1, 2]

    def test_http_csv_with_filter(self, mocker):
        """Test loading remote CSV with row filtering."""
        csv_data = pl.DataFrame({"id": [1, 2, 3, 4], "status": ["A", "B", "A", "C"]})
        mock_lazy = csv_data.lazy()

        mocker.patch("polars.scan_csv", return_value=mock_lazy)

        fs = FileSource(
            alias="filtered",
            path="http://example.com/filter.csv",
            row_query="status = 'A'",
        )
        result = load_source(fs)
        df = result.collect()

        # Should only have rows where status == 'A'
        assert df.shape[0] == 2
        assert df["status"].to_list() == ["A", "A"]


class TestRemoteJSONLoading:
    """Tests for loading JSON files from remote sources."""

    def test_http_json_basic(self, mocker):
        """Test loading a basic JSON file from HTTP URL."""
        json_content = '[{"id": 1, "name": "alice"}, {"id": 2, "name": "bob"}]'

        # Mock fsspec.open to return the JSON content
        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = json_content
        mock_fsspec_open = mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="test_json", path="http://example.com/data.json")
        result = load_source(fs)

        # Verify fsspec.open was called
        mock_fsspec_open.assert_called_once()
        call_args = mock_fsspec_open.call_args
        assert call_args[0][0] == "http://example.com/data.json"

        # Verify result
        df = result.collect()
        assert df.shape == (2, 2)
        assert "id" in df.columns
        assert "name" in df.columns

    def test_http_json_single_object(self, mocker):
        """Test loading JSON with a single object (not a list)."""
        json_content = '{"id": 1, "name": "alice", "score": 95.5}'

        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = json_content
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="single_obj", path="https://api.example.com/user.json")
        result = load_source(fs)

        df = result.collect()
        # Single object should be wrapped in a list, resulting in 1 row
        assert df.shape[0] == 1
        assert df["id"][0] == 1
        assert df["name"][0] == "alice"

    def test_http_json_primitives(self, mocker):
        """Test loading JSON with list of primitives."""
        json_content = "[1, 2, 3, 4, 5]"

        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = json_content
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="primitives", path="http://example.com/numbers.json")
        result = load_source(fs)

        df = result.collect()
        # Primitives should go into a 'value' column
        assert "value" in df.columns
        assert df["value"].to_list() == [1, 2, 3, 4, 5]

    def test_http_json_empty(self, mocker):
        """Test loading an empty JSON array."""
        json_content = "[]"

        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = json_content
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="empty", path="http://example.com/empty.json")
        result = load_source(fs)

        df = result.collect()
        # Empty JSON should return empty DataFrame
        assert df.shape[0] == 0

    def test_s3_json_with_credentials(self, mocker):
        """Test loading JSON from S3 path."""
        json_content = '[{"bucket": "test", "key": "data"}]'

        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = json_content
        mock_fsspec_open = mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="s3_data", path="s3://mybucket/path/to/data.json")
        result = load_source(fs)

        # Verify fsspec.open was called with S3 path
        mock_fsspec_open.assert_called_once()
        assert "s3://mybucket/path/to/data.json" in str(mock_fsspec_open.call_args)

        df = result.collect()
        assert df.shape[0] == 1
        assert df["bucket"][0] == "test"


class TestRemoteErrorHandling:
    """Tests for error handling with remote sources."""

    def test_http_json_decode_error(self, mocker):
        """Test error handling for invalid JSON content."""
        invalid_json = "not valid json {"

        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = invalid_json
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="bad_json", path="http://example.com/invalid.json")

        with pytest.raises(DataIngestError) as exc_info:
            load_source(fs).collect()

        assert "Failed to decode JSON" in str(exc_info.value)

    def test_http_json_file_not_found(self, mocker):
        """Test error handling for 404 Not Found."""
        mock_file = MagicMock()
        mock_file.__enter__.side_effect = FileNotFoundError("404 Not Found")
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="missing", path="http://example.com/missing.json")

        with pytest.raises(RemoteSourceError) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value).lower()
        assert "not found" in error_msg or "404" in error_msg
        # Should provide helpful hints about checking URL and permissions
        assert "url" in error_msg or "bucket" in error_msg or "permissions" in error_msg

    def test_http_json_timeout(self, mocker):
        """Test error handling for network timeout."""
        mock_file = MagicMock()
        mock_file.__enter__.side_effect = Exception("Connection timed out")
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="timeout", path="http://slow.example.com/data.json")

        with pytest.raises(RemoteSourceError) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value).lower()
        assert "timeout" in error_msg
        # Should provide helpful hint about network
        assert "network" in error_msg or "connection" in error_msg

    def test_s3_json_auth_error(self, mocker):
        """Test error handling for S3 authentication failure."""
        mock_file = MagicMock()
        mock_file.__enter__.side_effect = Exception("403 Forbidden")
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="auth_fail", path="s3://private-bucket/data.json")

        with pytest.raises(RemoteSourceError) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value)
        assert (
            "403" in error_msg
            or "unauthorized" in error_msg.lower()
            or "authentication" in error_msg.lower()
        )
        # Should provide helpful hints about credentials
        assert "AWS_ACCESS_KEY_ID" in error_msg or "credentials" in error_msg.lower()

    def test_http_csv_connection_error(self, mocker):
        """Test CSV loading with connection error."""
        # Mock scan_csv to raise a connection error
        mocker.patch("polars.scan_csv", side_effect=Exception("Connection refused"))

        fs = FileSource(
            alias="unreachable", path="http://unreachable.example.com/data.csv"
        )

        with pytest.raises(Exception) as exc_info:
            load_source(fs).collect()

        # Any exception mentioning connection should be raised
        assert (
            "connection" in str(exc_info.value).lower()
            or "refused" in str(exc_info.value).lower()
        )


class TestRemotePathDetection:
    """Tests for remote path detection utility."""

    def test_http_path_detected(self, mocker):
        """Test that HTTP paths are detected as remote."""
        csv_data = pl.DataFrame({"a": [1]}).lazy()
        mocker.patch("polars.scan_csv", return_value=csv_data)

        fs = FileSource(alias="http_test", path="http://example.com/data.csv")
        result = load_source(fs)

        # Should not raise FileNotFoundError for remote path
        assert isinstance(result, pl.LazyFrame)

    def test_s3_path_detected(self, mocker):
        """Test that S3 paths are detected as remote."""
        json_content = "[]"
        mock_file = MagicMock()
        mock_file.__enter__.return_value.read.return_value = json_content
        mocker.patch("fsspec.open", return_value=mock_file)

        fs = FileSource(alias="s3_test", path="s3://bucket/data.json")
        result = load_source(fs)

        # Should not raise FileNotFoundError for S3 path
        assert isinstance(result, pl.LazyFrame)

    def test_gs_path_detected(self, mocker):
        """Test that Google Cloud Storage paths are detected as remote."""
        csv_data = pl.DataFrame({"a": [1]}).lazy()
        mocker.patch("polars.scan_csv", return_value=csv_data)

        fs = FileSource(alias="gs_test", path="gs://bucket/data.csv")
        result = load_source(fs)

        # Should not raise FileNotFoundError for GCS path
        assert isinstance(result, pl.LazyFrame)

    def test_azure_path_detected(self, mocker):
        """Test that Azure Blob Storage paths are detected as remote."""
        csv_data = pl.DataFrame({"a": [1]}).lazy()
        mocker.patch("polars.scan_csv", return_value=csv_data)

        fs = FileSource(
            alias="azure_test",
            path="abfs://container@account.dfs.core.windows.net/data.csv",
        )
        result = load_source(fs)

        # Should not raise FileNotFoundError for Azure path
        assert isinstance(result, pl.LazyFrame)


class TestS3Loading:
    """Tests for loading CSV files from S3 buckets."""

    def test_s3_csv_basic(self, mocker):
        """Test loading CSV from S3 path."""
        csv_data = pl.DataFrame({"id": [1, 2, 3], "value": ["a", "b", "c"]})
        mock_lazy = csv_data.lazy()

        mock_scan_csv = mocker.patch("polars.scan_csv", return_value=mock_lazy)

        fs = FileSource(alias="s3_data", path="s3://my-bucket/data/file.csv")
        result = load_source(fs)

        # Verify S3 path passed to scan_csv
        mock_scan_csv.assert_called_once()
        assert "s3://my-bucket/data/file.csv" in str(mock_scan_csv.call_args)

        df = result.collect()
        assert df.shape == (3, 2)
        assert "id" in df.columns
        assert "value" in df.columns

    def test_s3_csv_auth_error(self, mocker):
        """Test S3 loading with authentication failure."""
        # Mock scan_csv to raise an exception indicating auth failure
        mock_scan_csv = mocker.patch(
            "polars.scan_csv", side_effect=Exception("403 Forbidden: Access Denied")
        )

        fs = FileSource(alias="private", path="s3://private-bucket/secret.csv")

        with pytest.raises(Exception) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value)
        assert "403" in error_msg or "forbidden" in error_msg.lower()

    def test_s3_csv_bucket_not_found(self, mocker):
        """Test S3 loading with non-existent bucket."""
        mock_scan_csv = mocker.patch(
            "polars.scan_csv",
            side_effect=Exception("404 Not Found: The specified bucket does not exist"),
        )

        fs = FileSource(alias="missing", path="s3://nonexistent-bucket/data.csv")

        with pytest.raises(Exception) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value)
        assert "404" in error_msg or "not found" in error_msg.lower()


class TestGCSAndAzureLoading:
    """Tests for loading CSV files from Google Cloud Storage and Azure Blob Storage."""

    def test_gcs_csv_basic(self, mocker):
        """Test loading CSV from Google Cloud Storage."""
        csv_data = pl.DataFrame({"col1": [1, 2], "col2": ["x", "y"]}).lazy()
        mock_scan_csv = mocker.patch("polars.scan_csv", return_value=csv_data)

        fs = FileSource(alias="gcs_data", path="gs://my-bucket/path/to/data.csv")
        result = load_source(fs)

        # Verify GCS path passed to scan_csv
        mock_scan_csv.assert_called_once()
        assert "gs://my-bucket/path/to/data.csv" in str(mock_scan_csv.call_args)

        df = result.collect()
        assert df.shape == (2, 2)

    def test_azure_csv_basic(self, mocker):
        """Test loading CSV from Azure Blob Storage."""
        csv_data = pl.DataFrame({"a": [10, 20], "b": [30, 40]}).lazy()
        mock_scan_csv = mocker.patch("polars.scan_csv", return_value=csv_data)

        # Azure ABFS path format
        fs = FileSource(
            alias="azure_data",
            path="abfs://container@storageaccount.dfs.core.windows.net/path/data.csv",
        )
        result = load_source(fs)

        # Verify Azure path passed to scan_csv
        mock_scan_csv.assert_called_once()
        assert "abfs://" in str(mock_scan_csv.call_args)

        df = result.collect()
        assert df.shape == (2, 2)

    def test_gcs_auth_error(self, mocker):
        """Test GCS authentication failure."""
        mocker.patch(
            "polars.scan_csv",
            side_effect=Exception("401 Unauthorized: Invalid credentials"),
        )

        fs = FileSource(alias="gcs_private", path="gs://private-bucket/data.csv")

        with pytest.raises(Exception) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value)
        assert "401" in error_msg or "unauthorized" in error_msg.lower()

    def test_azure_auth_error(self, mocker):
        """Test Azure authentication failure."""
        mocker.patch("polars.scan_csv", side_effect=Exception("403 Forbidden"))

        fs = FileSource(
            alias="azure_private",
            path="abfs://container@account.dfs.core.windows.net/secret.csv",
        )

        with pytest.raises(Exception) as exc_info:
            load_source(fs).collect()

        error_msg = str(exc_info.value)
        assert "403" in error_msg or "forbidden" in error_msg.lower()


class TestRemoteJSONLLoading:
    """Tests for loading JSONL files from remote HTTP/HTTPS sources."""

    def test_http_jsonl_basic(self, mocker):
        """Test loading a basic JSONL file from HTTP URL."""
        # Mock Polars scan_ndjson to return a test LazyFrame
        jsonl_data = pl.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
        mock_lazy = jsonl_data.lazy()

        mock_scan_ndjson = mocker.patch("polars.scan_ndjson", return_value=mock_lazy)

        fs = FileSource(alias="test_http_jsonl", path="http://example.com/data.jsonl")
        result = load_source(fs)

        # Verify scan_ndjson was called with the remote path
        mock_scan_ndjson.assert_called_once()
        assert "http://example.com/data.jsonl" in str(mock_scan_ndjson.call_args)

        # Verify result is a LazyFrame
        assert isinstance(result, pl.LazyFrame)
        df = result.collect()
        assert df.shape == (3, 2)
        assert df.columns == ["col1", "col2"]


class TestRemoteArrowLoading:
    """Tests for loading Arrow/IPC files from remote sources."""

    def test_http_arrow_basic(self, mocker):
        """Test loading a basic Arrow file from HTTP URL."""
        arrow_data = pl.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
        mock_lazy = arrow_data.lazy()

        mock_scan_ipc = mocker.patch("polars.scan_ipc", return_value=mock_lazy)

        fs = FileSource(alias="test_arrow", path="http://example.com/data.arrow")
        result = load_source(fs)

        mock_scan_ipc.assert_called_once()
        assert "http://example.com/data.arrow" in str(mock_scan_ipc.call_args)

        assert isinstance(result, pl.LazyFrame)
        df = result.collect()
        assert df.equals(arrow_data)


class TestRemoteTSVLoading:
    """Tests for loading TSV files from remote sources."""

    def test_http_tsv_basic(self, mocker):
        """Test loading a basic TSV file from HTTP URL."""
        tsv_data = pl.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
        mock_lazy = tsv_data.lazy()

        mock_scan_csv = mocker.patch("polars.scan_csv", return_value=mock_lazy)

        fs = FileSource(alias="test_tsv", path="http://example.com/data.tsv")
        result = load_source(fs)

        mock_scan_csv.assert_called_once()
        args, kwargs = mock_scan_csv.call_args
        assert args[0] == "http://example.com/data.tsv"
        assert kwargs.get("separator") == "\t"

        assert isinstance(result, pl.LazyFrame)
        df = result.collect()
        assert df.equals(tsv_data)
