# tests/conftest.py
import os
import sys

# Ensure src is in sys.path for all tests
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

import json
from pathlib import Path

import polars as pl
import pytest
import yaml

# --- Directory Fixtures (Unchanged) ---


@pytest.fixture(scope="session")
def test_data_dir_session(tmp_path_factory):
    """Session-scoped temporary directory for generating test data."""
    return tmp_path_factory.mktemp(
        "quivra_test_data_session"
    )  # Added _session for clarity


@pytest.fixture
def test_data_dir(tmp_path):
    """Function-scoped temporary directory (using pytest's built-in tmp_path)."""
    data_path = tmp_path / "data"
    data_path.mkdir(exist_ok=True)
    return data_path


# --- Sample Data Files (Unchanged, but ensure paths are relative if tests change CWD) ---


@pytest.fixture(scope="session")
def sample_csv_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_basic.csv"
    if not path.exists():  # Create only if it doesn't exist (session scope)
        df = pl.DataFrame(
            {
                "id": [1, 2, 3, 4],
                "group": ["A", "A", "B", "B"],
                "value1": [10, 12, 100, 105],
                "value2": [0.1, 0.2, None, 0.4],
                "text": ["apple", "banana", "apple", "orange"],
            }
        )
        df.write_csv(path)
    return path


@pytest.fixture(scope="session")
def sample_json_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_basic.json"
    if not path.exists():
        data = [
            {"id": 1, "name": "itemA", "category": "X"},
            {"id": 2, "name": "itemB", "category": "Y"},
            {"id": 3, "name": "itemC", "category": "X"},
        ]
        with open(path, "w") as f:
            json.dump(data, f)
    return path


@pytest.fixture(scope="session")
def sample_nested_json_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_nested.json"
    if not path.exists():
        data = {
            "metadata": {"source": "test", "timestamp": "2025-01-01"},
            "results": [
                {
                    "item_id": "i1",
                    "score": 95.5,
                    "details": {"valid": True, "count": 5},
                },
                {
                    "item_id": "i2",
                    "score": 88.0,
                    "details": {"valid": False, "count": 2},
                },
                {
                    "item_id": "i3",
                    "score": 99.1,
                    "details": {"valid": True, "count": 10},
                },
            ],
        }
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
    return path


@pytest.fixture(scope="session")
def sample_csv_with_json_path(test_data_dir_session: Path) -> Path:
    path = test_data_dir_session / "sample_with_json_col.csv"
    if not path.exists():
        df = pl.DataFrame(
            {
                "record_id": ["R1", "R2", "R3"],
                "attributes": [
                    '{"color": "red", "size": 10}',
                    '{"color": "blue", "size": 5, "extra": true}',
                    '{"color": "red", "size": 12}',
                ],
                "other_data": [100, 200, 150],
            }
        )
        df.write_csv(path)
    return path


# --- Sample Config Files (Updated basic_config_yaml) ---


@pytest.fixture
def basic_config_yaml_content(
    sample_csv_path: Path,
) -> str:  # Renamed to avoid confusion
    """Provides YAML content string for a basic config, updated for new model names."""
    # Ensure path is correctly formatted for YAML, especially on Windows
    escaped_path = str(sample_csv_path).replace("\\", "\\\\")
    return f"""
data_sources: # Renamed from datasets
  - name: ds_basic
    files:
      - alias: f_csv
        path: "{escaped_path}"
analysis_tasks: # Renamed from estimators
  - name: task_basic # Renamed from est_basic
    dataset: ds_basic # Now data_source_name, but alias "dataset" works
    view: column_global # Renamed from vertical-multi, now data_view_strategy (alias "view")
    # strategy_options: {{}} # Explicitly empty if no options for column_global
    default_metrics: [data_exists_in_slice] # Assuming this metric exists
"""


@pytest.fixture
def config_file_factory(tmp_path):
    """Factory to create temporary config files."""

    def _create_config(filename: str, content: str):
        path = tmp_path / filename
        path.write_text(content)
        return path

    return _create_config


@pytest.fixture
def basic_config_file(config_file_factory, basic_config_yaml_content):
    """Creates a basic config file using the factory and new YAML content."""
    return config_file_factory("basic_config.yaml", basic_config_yaml_content)


# --- Task 6.1.8: DataFrame Fixtures ---


@pytest.fixture
def sample_csv_df() -> pl.DataFrame:
    """Provides a sample CSV-like DataFrame for testing."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "group": ["A", "A", "B", "B", "C"],
            "value1": [10, 12, 100, 105, 50],
            "value2": [0.1, 0.2, None, 0.4, 0.3],
            "text": ["apple", "banana", "apple", "orange", "grape"],
            "score": [85.5, 92.0, 78.5, 88.0, 95.5],
        }
    )


@pytest.fixture
def sample_json_df() -> pl.DataFrame:
    """Provides a sample JSON-like DataFrame for testing."""
    return pl.DataFrame(
        {
            "id": [1, 2, 3, 4],
            "name": ["itemA", "itemB", "itemC", "itemD"],
            "category": ["X", "Y", "X", "Z"],
            "price": [19.99, 29.99, 15.50, 45.00],
            "in_stock": [True, True, False, True],
        }
    )


@pytest.fixture
def sample_parquet_df() -> pl.DataFrame:
    """Provides a sample Parquet-like DataFrame for testing."""
    return pl.DataFrame(
        {
            "timestamp": ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"],
            "user_id": [101, 102, 101, 103],
            "event_type": ["login", "purchase", "logout", "login"],
            "duration_sec": [120, 45, 10, 90],
            "value": [0.0, 99.99, 0.0, 49.50],
        }
    )


# --- Task 6.1.9: Temporary File Fixtures ---


@pytest.fixture
def temp_config_file(tmp_path):
    """Factory fixture to create temporary config files for testing.

    Usage:
        def test_something(temp_config_file):
            config_path = temp_config_file("test.yaml", "data_sources: []")
            # Use config_path in test
    """

    def _create_config(filename: str, content: str) -> Path:
        """Create a temporary config file with given content."""
        config_path = tmp_path / filename
        config_path.write_text(content)
        return config_path

    return _create_config


@pytest.fixture
def temp_csv_file(tmp_path):
    """Factory fixture to create temporary CSV files for testing.

    Usage:
        def test_something(temp_csv_file):
            df = pl.DataFrame({"col1": [1, 2], "col2": [3, 4]})
            csv_path = temp_csv_file("test.csv", df)
            # Use csv_path in test
    """

    def _create_csv(filename: str, dataframe: pl.DataFrame) -> Path:
        """Create a temporary CSV file from a DataFrame."""
        csv_path = tmp_path / filename
        dataframe.write_csv(csv_path)
        return csv_path

    return _create_csv


@pytest.fixture
def temp_json_file(tmp_path):
    """Factory fixture to create temporary JSON files for testing.

    Usage:
        def test_something(temp_json_file):
            data = {"key": "value"}
            json_path = temp_json_file("test.json", data)
            # Use json_path in test
    """

    def _create_json(filename: str, data: dict | list) -> Path:
        """Create a temporary JSON file from data."""
        json_path = tmp_path / filename
        with open(json_path, "w") as f:
            json.dump(data, f, indent=2)
        return json_path

    return _create_json


@pytest.fixture
def temp_parquet_file(tmp_path):
    """Factory fixture to create temporary Parquet files for testing.

    Usage:
        def test_something(temp_parquet_file):
            df = pl.DataFrame({"col1": [1, 2], "col2": [3, 4]})
            parquet_path = temp_parquet_file("test.parquet", df)
            # Use parquet_path in test
    """

    def _create_parquet(filename: str, dataframe: pl.DataFrame) -> Path:
        """Create a temporary Parquet file from a DataFrame."""
        parquet_path = tmp_path / filename
        dataframe.write_parquet(parquet_path)
        return parquet_path

    return _create_parquet


# --- Task 6.1.10: Registry Cleanup Fixture ---


@pytest.fixture
def registry_cleanup():
    """Fixture to isolate metric registry state between tests.

    Saves the current registry state before the test and restores it after,
    preventing test pollution from custom metric registrations.

    Usage:
        def test_custom_metric(registry_cleanup):
            # Register custom metric
            # Test will automatically clean up after
    """
    # Import here to avoid circular dependencies
    from quivra.registry import _REGISTRY

    # Save current state
    original_registry = _REGISTRY.copy()

    # Yield control to test
    yield

    # Restore original state after test
    _REGISTRY.clear()
    _REGISTRY.update(original_registry)
