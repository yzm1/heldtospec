# tests/unit/test_fixtures.py
"""Test suite for conftest.py fixtures to verify they work correctly."""

import json
from pathlib import Path

import polars as pl
import pytest


class TestDataFrameFixtures:
    """Test DataFrame fixtures from conftest.py."""

    def test_sample_csv_df(self, sample_csv_df):
        """Test that sample_csv_df fixture provides a valid DataFrame."""
        assert isinstance(sample_csv_df, pl.DataFrame)
        assert sample_csv_df.height > 0
        assert "id" in sample_csv_df.columns
        assert "value1" in sample_csv_df.columns
        assert "text" in sample_csv_df.columns

    def test_sample_json_df(self, sample_json_df):
        """Test that sample_json_df fixture provides a valid DataFrame."""
        assert isinstance(sample_json_df, pl.DataFrame)
        assert sample_json_df.height > 0
        assert "id" in sample_json_df.columns
        assert "name" in sample_json_df.columns
        assert "category" in sample_json_df.columns

    def test_sample_parquet_df(self, sample_parquet_df):
        """Test that sample_parquet_df fixture provides a valid DataFrame."""
        assert isinstance(sample_parquet_df, pl.DataFrame)
        assert sample_parquet_df.height > 0
        assert "timestamp" in sample_parquet_df.columns
        assert "user_id" in sample_parquet_df.columns
        assert "event_type" in sample_parquet_df.columns


class TestTempFileFixtures:
    """Test temporary file factory fixtures from conftest.py."""

    def test_temp_config_file(self, temp_config_file):
        """Test that temp_config_file factory creates valid config files."""
        config_content = "data_sources:\n  - name: test\n"
        config_path = temp_config_file("test_config.yaml", config_content)

        assert isinstance(config_path, Path)
        assert config_path.exists()
        assert config_path.name == "test_config.yaml"
        assert config_path.read_text() == config_content

    def test_temp_csv_file(self, temp_csv_file):
        """Test that temp_csv_file factory creates valid CSV files."""
        df = pl.DataFrame({"col1": [1, 2, 3], "col2": ["a", "b", "c"]})
        csv_path = temp_csv_file("test.csv", df)

        assert isinstance(csv_path, Path)
        assert csv_path.exists()
        assert csv_path.suffix == ".csv"

        # Verify content
        loaded_df = pl.read_csv(csv_path)
        assert loaded_df.height == 3
        assert "col1" in loaded_df.columns
        assert "col2" in loaded_df.columns

    def test_temp_json_file(self, temp_json_file):
        """Test that temp_json_file factory creates valid JSON files."""
        data = {"key1": "value1", "key2": [1, 2, 3]}
        json_path = temp_json_file("test.json", data)

        assert isinstance(json_path, Path)
        assert json_path.exists()
        assert json_path.suffix == ".json"

        # Verify content
        with open(json_path) as f:
            loaded_data = json.load(f)
        assert loaded_data == data

    def test_temp_parquet_file(self, temp_parquet_file):
        """Test that temp_parquet_file factory creates valid Parquet files."""
        df = pl.DataFrame(
            {"col1": [1, 2, 3], "col2": [4.5, 5.5, 6.5], "col3": ["x", "y", "z"]}
        )
        parquet_path = temp_parquet_file("test.parquet", df)

        assert isinstance(parquet_path, Path)
        assert parquet_path.exists()
        assert parquet_path.suffix == ".parquet"

        # Verify content
        loaded_df = pl.read_parquet(parquet_path)
        assert loaded_df.height == 3
        assert "col1" in loaded_df.columns
        assert "col2" in loaded_df.columns
        assert "col3" in loaded_df.columns


class TestRegistryCleanupFixture:
    """Test registry_cleanup fixture from conftest.py."""

    def test_registry_cleanup_isolates_tests(self, registry_cleanup):
        """Test that registry_cleanup fixture isolates metric registry state."""
        from quivra.registry import _REGISTRY, register

        # Get initial registry size
        initial_size = len(_REGISTRY)

        # Register a temporary metric
        @register(description="Temporary test metric")
        def test_temporary_metric(df: pl.DataFrame) -> dict:
            return {"result": 42}

        # Verify metric was registered
        assert len(_REGISTRY) == initial_size + 1
        assert "test_temporary_metric" in _REGISTRY

        # After test completes, fixture should clean up (tested by subsequent tests)

    def test_registry_state_after_cleanup(self):
        """Test that registry state is restored after previous test."""
        from quivra.registry import _REGISTRY

        # Verify the temporary metric from previous test is NOT in registry
        assert "test_temporary_metric" not in _REGISTRY

        # This confirms registry_cleanup worked in the previous test


class TestFixtureInteraction:
    """Test interaction between different fixtures."""

    def test_create_csv_from_sample_df(self, temp_csv_file, sample_csv_df):
        """Test using temp_csv_file with sample_csv_df."""
        csv_path = temp_csv_file("from_sample.csv", sample_csv_df)

        assert csv_path.exists()

        # Verify data matches
        loaded_df = pl.read_csv(csv_path)
        assert loaded_df.height == sample_csv_df.height
        assert set(loaded_df.columns) == set(sample_csv_df.columns)

    def test_create_parquet_from_sample_df(self, temp_parquet_file, sample_json_df):
        """Test using temp_parquet_file with sample_json_df."""
        parquet_path = temp_parquet_file("from_sample.parquet", sample_json_df)

        assert parquet_path.exists()

        # Verify data matches
        loaded_df = pl.read_parquet(parquet_path)
        assert loaded_df.height == sample_json_df.height
        assert set(loaded_df.columns) == set(sample_json_df.columns)
