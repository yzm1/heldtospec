# tests/conftest.py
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
