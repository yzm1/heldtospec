import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.output.plugins import CsvOutput, JsonOutput, ParquetOutput, StdoutOutput
from quivra.output.registry import output_registry


# Mock ValidationResult
class MockValidationResult:
    def __init__(self, df):
        self.results = df


@pytest.fixture
def sample_result():
    df = pl.DataFrame(
        {
            "metric": ["row_count", "null_count"],
            "value": [100, 0],
            "column": [None, "id"],
        }
    )
    return MockValidationResult(df)


def test_registry_contains_defaults():
    available = output_registry.list_available()
    assert "json" in available
    assert "csv" in available
    assert "parquet" in available
    assert "stdout" in available


def test_json_output(sample_result, tmp_path):
    output_file = tmp_path / "results.json"
    plugin = JsonOutput()
    plugin.write(sample_result, {"path": str(output_file)})

    assert output_file.exists()
    content = json.loads(output_file.read_text())
    assert len(content) == 2
    assert content[0]["metric"] == "row_count"


def test_csv_output(sample_result, tmp_path):
    output_file = tmp_path / "results.csv"
    plugin = CsvOutput()
    plugin.write(sample_result, {"path": str(output_file)})

    assert output_file.exists()
    content = output_file.read_text()
    assert "row_count" in content
    assert "100" in content


def test_parquet_output(sample_result, tmp_path):
    output_file = tmp_path / "results.parquet"
    plugin = ParquetOutput()
    plugin.write(sample_result, {"path": str(output_file)})

    assert output_file.exists()
    df = pl.read_parquet(output_file)
    assert df.height == 2
    assert df["metric"][0] == "row_count"


def test_stdout_output(sample_result, capsys):
    plugin = StdoutOutput()
    plugin.write(sample_result, {})

    captured = capsys.readouterr()
    assert "row_count" in captured.out
    assert "null_count" in captured.out
