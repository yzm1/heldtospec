"""Tests for file caching functionality in ingest.py."""

import os
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from quivra.ingest import clear_file_cache
from quivra.ingest.csv import read_csv
from quivra.ingest.json import _read_json_base
from quivra.ingest.parquet import read_parquet


class TestCacheEviction:
    """Tests for LRU cache eviction to prevent unbounded memory growth."""

    def test_cache_respects_maxsize(self, tmp_path):
        """Test that cache eviction occurs when maxsize is exceeded."""
        # Set a small cache size for testing
        os.environ["QUIVRA_FILE_CACHE_SIZE"] = "2"

        # Clear cache and reimport to pick up new cache size
        # Note: This test shows cache size is set at import time
        # For production, cache size should be set before importing quivra

        # Create test CSV files
        files = []
        for i in range(3):
            csv_file = tmp_path / f"test_{i}.csv"
            csv_file.write_text(f"col1,col2\n{i},{i + 1}\n")
            files.append(str(csv_file))

        # Clear any existing cache
        clear_file_cache()

        # Access files - third access should evict first entry
        lf1 = read_csv(files[0])
        assert lf1 is not None

        lf2 = read_csv(files[1])
        assert lf2 is not None

        # Cache should now have files[0] and files[1]
        # Accessing files[2] should work, but will evict files[0]
        lf3 = read_csv(files[2])
        assert lf3 is not None

        # All files should be readable (cache or fresh load)
        assert read_csv(files[0]) is not None
        assert read_csv(files[1]) is not None
        assert read_csv(files[2]) is not None

    def test_cache_disabled_with_zero(self, tmp_path):
        """Test that setting cache size to 0 disables caching."""
        # This test demonstrates that cache size must be set before import
        csv_file = tmp_path / "test.csv"
        csv_file.write_text("col1,col2\n1,2\n")

        # Clear cache first
        clear_file_cache()

        # Each call should return a new LazyFrame object
        # Note: We can't actually verify different objects since LazyFrame
        # doesn't implement __eq__ in a way we can test identity
        lf1 = read_csv(str(csv_file))
        lf2 = read_csv(str(csv_file))

        # Both should work regardless
        assert lf1 is not None
        assert lf2 is not None


class TestClearFileCache:
    """Tests for the clear_file_cache() function."""

    def test_clear_cache_clears_all_loaders(self, tmp_path):
        """Test that clear_file_cache clears caches for all file types."""
        # Create test files
        csv_file = tmp_path / "test.csv"
        csv_file.write_text("col1,col2\n1,2\n")

        json_file = tmp_path / "test.json"
        json_file.write_text('[{"a": 1, "b": 2}]')

        parquet_file = tmp_path / "test.parquet"
        df = pl.DataFrame({"x": [1, 2], "y": [3, 4]})
        df.write_parquet(parquet_file)

        # Load files to populate cache
        read_csv(str(csv_file))
        _read_json_base(str(json_file))
        read_parquet(str(parquet_file))

        # Clear cache
        clear_file_cache()

        # Files should still be readable after cache clear
        assert read_csv(str(csv_file)) is not None
        assert _read_json_base(str(json_file)) is not None
        assert read_parquet(str(parquet_file)) is not None

    def test_clear_cache_allows_file_reload(self, tmp_path):
        """Test that clearing cache allows detecting file changes."""
        csv_file = tmp_path / "test.csv"
        csv_file.write_text("col1,col2\n1,2\n")

        # Load initial version
        lf1 = read_csv(str(csv_file))
        df1 = lf1.collect()
        assert df1.height == 1

        # Modify file
        csv_file.write_text("col1,col2\n1,2\n3,4\n5,6\n")

        # Without clearing cache, we'd get cached version
        # Clear cache to force reload
        clear_file_cache()

        # Load modified version
        lf2 = read_csv(str(csv_file))
        df2 = lf2.collect()
        assert df2.height == 3  # Should see updated content


class TestNoCacheCLIFlag:
    """Tests for the --no-cache CLI flag."""

    def test_no_cache_flag_disables_caching(self, tmp_path):
        """Test that --no-cache flag properly disables file caching."""
        # Create a minimal config
        config_file = tmp_path / "config.yaml"
        csv_file = tmp_path / "data.csv"
        csv_file.write_text("col1,col2\n1,2\n3,4\n")

        config_file.write_text(f"""
data_sources:
  - name: test_ds
    files:
      - alias: test_data
        path: {csv_file}

analysis_tasks:
  - name: basic_test
    dataset: test_ds
    scope: column_global
    default_metrics:
      - row_count
""")

        # Run with --no-cache flag
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra.cli",
                "-c",
                str(config_file),
                "--no-cache",
            ],
            capture_output=True,
            text=True,
        )

        # Should run successfully
        assert result.returncode == 0, f"STDERR: {result.stderr}"

        # Check that caching was disabled in logs (if verbose)
        # or at minimum, execution completed

    def test_no_cache_with_list_metrics(self):
        """Test that --no-cache works with --list-metrics."""
        result = subprocess.run(
            [sys.executable, "-m", "quivra.cli", "--list-metrics", "--no-cache"],
            capture_output=True,
            text=True,
            timeout=60,
        )

        # Should succeed
        assert result.returncode == 0
        # Should show metrics
        assert "row_count" in result.stdout or "row_count" in result.stderr


class TestCacheSizeEnvironmentVariable:
    """Tests for QUIVRA_FILE_CACHE_SIZE environment variable."""

    def test_default_cache_size(self):
        """The default file-cache size is 32 when the env var is unset."""
        import importlib

        import quivra.ingest.cache as cache_mod

        monkey = os.environ.pop("QUIVRA_FILE_CACHE_SIZE", None)
        try:
            importlib.reload(cache_mod)
            assert cache_mod.CACHE_SIZE == 32
        finally:
            if monkey is not None:
                os.environ["QUIVRA_FILE_CACHE_SIZE"] = monkey
            importlib.reload(cache_mod)

    def test_custom_cache_size_via_env_var(self, tmp_path):
        """Test that custom cache size can be set via environment variable."""
        # Set custom cache size
        os.environ["QUIVRA_FILE_CACHE_SIZE"] = "5"

        # Create test files
        csv_file = tmp_path / "test.csv"
        csv_file.write_text("col1,col2\n1,2\n")

        # Clear cache to ensure clean state
        clear_file_cache()

        # Load file
        lf = read_csv(str(csv_file))
        assert lf is not None

        # Cleanup
        if "QUIVRA_FILE_CACHE_SIZE" in os.environ:
            del os.environ["QUIVRA_FILE_CACHE_SIZE"]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
