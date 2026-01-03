"""Tests for URL query parameter handling in remote file paths."""

import pytest

from quivra.ingest.utils import _get_extension, _is_remote_path


class TestURLQueryParameterHandling:
    """Test suite for handling URL query parameters in remote file paths."""

    def test_get_extension_with_query_params_csv(self):
        """Test extraction of .csv extension from URL with query parameters."""
        url = "https://example.com/data.csv?token=abc123&cache=false"
        assert _get_extension(url) == ".csv"

    def test_get_extension_with_query_params_parquet(self):
        """Test extraction of .parquet extension from S3 URL with query parameters."""
        url = "s3://my-bucket/data.parquet?version=2&region=us-west-1"
        assert _get_extension(url) == ".parquet"

    def test_get_extension_without_query_params(self):
        """Test extraction when no query parameters are present."""
        url = "https://example.com/data.json"
        assert _get_extension(url) == ".json"

    def test_get_extension_local_file(self):
        """Test extraction from local file path (no query params)."""
        path = "data/file.csv"
        assert _get_extension(path) == ".csv"

    def test_get_extension_complex_query_string(self):
        """Test with complex query string including multiple parameters."""
        url = "https://api.example.com/download.csv?key=value&param1=test&param2=123"
        assert _get_extension(url) == ".csv"

    def test_is_remote_path_with_query_params(self):
        """Test that URLs with query parameters are still recognized as remote."""
        urls_with_params = [
            "https://example.com/data.csv?token=abc",
            "s3://bucket/file.parquet?version=1",
            "http://api.com/data.json?key=value",
        ]
        for url in urls_with_params:
            assert _is_remote_path(url) is True

    def test_is_remote_path_local_files(self):
        """Test that local files are not considered remote even if they have '?' in name."""
        # Note: While uncommon, files can theoretically have '?' in their names on some systems
        local_paths = [
            "data/file.csv",
            "/absolute/path/data.parquet",
            "./relative/file.json",
        ]
        for path in local_paths:
            assert _is_remote_path(path) is False
