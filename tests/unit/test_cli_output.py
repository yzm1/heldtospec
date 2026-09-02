"""Tests for output formatting module."""

from pathlib import Path

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.cli.output import OutputFormat, output_results
from heldtospec.errors import ConfigError


@pytest.fixture
def sample_df():
    """Create a sample DataFrame for testing."""
    return pl.DataFrame(
        {
            "task_name": ["task1", "task2", "task3"],
            "metric_name": ["row_count", "column_mean", "column_null_percentage"],
            "result": [100.0, 42.5, 0.05],  # All floats
        }
    )


@pytest.fixture
def empty_df():
    """Create an empty DataFrame."""
    return pl.DataFrame()


def test_output_markdown_to_stdout(sample_df, capsys):
    """Test markdown output to stdout."""
    output_results(sample_df, OutputFormat.MARKDOWN)

    captured = capsys.readouterr()
    output = captured.out

    # Should contain column headers
    assert "task_name" in output
    assert "metric_name" in output
    assert "result" in output

    # Should contain data
    assert "task1" in output
    assert "row_count" in output
    assert "100" in output


def test_output_records_action_on_the_same_public_result(sample_df, tmp_path):
    result = ValidationResult.from_pipeline(sample_df, exit_code=0)
    output_path = tmp_path / "results.csv"

    output_results(result, OutputFormat.CSV, output_path)

    assert result.action_outcomes == [
        {
            "name": "output:csv",
            "status": "success",
            "required": True,
            "error": None,
            "details": {"path": str(output_path)},
        }
    ]


def test_output_markdown_empty_df(empty_df, capsys):
    """Test markdown output with empty DataFrame."""
    output_results(empty_df, OutputFormat.MARKDOWN)

    captured = capsys.readouterr()
    output = captured.out + captured.err

    # Should indicate no results
    assert "No results" in output or "empty" in output.lower()


def test_output_json_to_stdout(sample_df, capsys):
    """Test JSON output to stdout."""
    output_results(sample_df, OutputFormat.JSON)

    captured = capsys.readouterr()
    output = captured.out

    # Should be valid JSON with data
    assert "{" in output
    assert "task_name" in output
    assert "task1" in output


def test_output_json_to_file(sample_df, tmp_path):
    """Test JSON output to file."""
    output_file = tmp_path / "results.json"

    output_results(sample_df, OutputFormat.JSON, output_file)

    assert output_file.exists()
    content = output_file.read_text()

    # Should contain JSON data
    assert "task_name" in content
    assert "task1" in content


def test_output_csv_to_stdout(sample_df, capsys):
    """Test CSV output to stdout."""
    output_results(sample_df, OutputFormat.CSV)

    captured = capsys.readouterr()
    output = captured.out

    # Should be CSV format with headers
    lines = output.strip().split("\n")
    assert len(lines) >= 2  # Header + at least one row
    assert "task_name,metric_name,result" in lines[0]
    assert "task1" in lines[1]


def test_output_csv_to_file(sample_df, tmp_path):
    """Test CSV output to file."""
    output_file = tmp_path / "results.csv"

    output_results(sample_df, OutputFormat.CSV, output_file)

    assert output_file.exists()
    content = output_file.read_text()

    # Should contain CSV data
    lines = content.strip().split("\n")
    assert len(lines) == 4  # Header + 3 rows
    assert "task_name" in lines[0]


def test_output_parquet_to_file(sample_df, tmp_path):
    """Test Parquet output to file."""
    output_file = tmp_path / "results.parquet"

    output_results(sample_df, OutputFormat.PARQUET, output_file)

    assert output_file.exists()

    # Read back and verify
    df_read = pl.read_parquet(output_file)
    assert df_read.height == 3
    assert "task_name" in df_read.columns


def test_output_parquet_requires_path(sample_df):
    """Test that Parquet output requires output path."""
    with pytest.raises(ConfigError, match="Parquet output requires"):
        output_results(sample_df, OutputFormat.PARQUET, output_path=None)


def test_output_creates_parent_directories(sample_df, tmp_path):
    """Test that output creates parent directories if needed."""
    output_file = tmp_path / "subdir" / "nested" / "results.csv"

    output_results(sample_df, OutputFormat.CSV, output_file)

    assert output_file.exists()
    assert output_file.parent.exists()


def test_output_markdown_orders_task_name_first(capsys):
    """Test that task_name column appears first in markdown output."""
    df = pl.DataFrame(
        {
            "metric_name": ["row_count"],
            "result": [100],
            "task_name": ["task1"],  # Not first in DataFrame
        }
    )

    output_results(df, OutputFormat.MARKDOWN)

    captured = capsys.readouterr()
    output = captured.out

    # task_name should appear before other columns in header
    lines = output.split("\n")
    header_line = next((line for line in lines if "task_name" in line), "")

    # In the header row, task_name should come before metric_name
    if header_line:
        print(f"Header line: {header_line}")
        task_pos = header_line.find("task_name")
        metric_pos = header_line.find("metric_name")
        print(f"Positions: task={task_pos}, metric={metric_pos}")
        assert task_pos < metric_pos, "task_name should be first column"


def test_output_format_enum_values():
    """Test OutputFormat enum has expected values."""
    assert OutputFormat.MARKDOWN.value == "markdown"
    assert OutputFormat.JSON.value == "json"
    assert OutputFormat.CSV.value == "csv"
    assert OutputFormat.PARQUET.value == "parquet"


def test_output_results_with_path_object(sample_df, tmp_path):
    """Test that output_results accepts Path objects."""
    output_file = Path(tmp_path) / "results.csv"

    # Should work with Path object
    output_results(sample_df, OutputFormat.CSV, output_file)

    assert output_file.exists()


def test_output_results_with_string_path(sample_df, tmp_path):
    """Test that output_results accepts string paths."""
    output_file = str(tmp_path / "results.csv")

    # Should work with string path
    output_results(sample_df, OutputFormat.CSV, output_file)

    assert Path(output_file).exists()


def test_output_plugins_receive_the_public_validation_result(sample_df, monkeypatch):
    from heldtospec import ValidationResult
    from heldtospec.output.registry import output_registry

    received = []

    class CapturingOutput:
        def write(self, result, config):
            received.append((result, config))

    monkeypatch.setattr(output_registry, "get", lambda _name: CapturingOutput)

    output_results(sample_df, OutputFormat.CSV)

    assert len(received) == 1
    assert type(received[0][0]) is ValidationResult
    assert received[0][0].results.equals(sample_df)


def test_output_plugins_receive_the_exact_result_instance(sample_df, monkeypatch):
    """CLI rendering must not replace a failed result with ``passed=True``."""
    from heldtospec import ValidationResult
    from heldtospec.output.registry import output_registry

    received = []

    class CapturingOutput:
        def write(self, result, config):
            received.append((result, config))

    monkeypatch.setattr(output_registry, "get", lambda _name: CapturingOutput)
    expected = ValidationResult.from_pipeline(sample_df, exit_code=4)

    output_results(expected, OutputFormat.JSON)

    assert received[0][0] is expected
    assert received[0][0].passed is False
    assert received[0][0].exit_code == 4
    assert received[0][1]["envelope"] is False
