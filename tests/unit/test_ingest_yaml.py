from unittest.mock import mock_open, patch

import polars as pl
import pytest
import yaml

from quivra.errors import DataIngestError
from quivra.ingest.yaml import read_yaml


def test_read_yaml_list(tmp_path):
    """Test reading a YAML list of dicts."""
    data = [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}]
    content = yaml.dump(data)

    file_path = tmp_path / "test.yaml"
    file_path.write_text(content)

    df = read_yaml(str(file_path))
    assert isinstance(df, pl.DataFrame)
    assert df.to_dicts() == data


def test_read_yaml_dict(tmp_path):
    """Test reading a YAML dict (single record)."""
    data = {"a": 1, "b": "x"}
    content = yaml.dump(data)

    file_path = tmp_path / "test.yaml"
    file_path.write_text(content)

    df = read_yaml(str(file_path))
    assert isinstance(df, pl.DataFrame)
    assert df.to_dicts() == [data]


def test_read_yaml_nested(tmp_path):
    """Test reading nested YAML."""
    data = {"results": {"items": [{"val": 1}, {"val": 2}]}}
    content = yaml.dump(data)

    file_path = tmp_path / "test.yaml"
    file_path.write_text(content)

    df = read_yaml(str(file_path))
    # Should be a single row with a struct column 'results'
    assert df.shape == (1, 1)
    assert "results" in df.columns


def test_read_yaml_error():
    """Test error handling."""
    with pytest.raises(DataIngestError):
        read_yaml("non_existent.yaml")
