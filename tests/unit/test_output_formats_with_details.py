"""Tests for JSON and CSV output with MetricResult details and metadata."""

import json
import tempfile
from pathlib import Path

import polars as pl
import pytest

from quivra.cli.output import OutputFormat, output_results, results_to_dataframe
from quivra.metric_result import MetricResult


class TestJSONOutputWithMetricResult:
    """Tests for JSON output with MetricResult details and metadata."""

    def test_json_output_includes_details(self, capsys):
        """JSON output includes details field from MetricResult."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "stats",
                "column": "age",
                "value": MetricResult(
                    value=42.5,
                    details={"mean": 42.5, "std": 10.2, "count": 100},
                ),
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.JSON)

        captured = capsys.readouterr()
        json_output = json.loads(captured.out)

        assert len(json_output) == 1
        row = json_output[0]
        assert row["metric"] == "stats"
        assert "details" in row
        # Details should be JSON string, parse it
        details = json.loads(row["details"])
        assert details["mean"] == 42.5
        assert details["std"] == 10.2
        assert details["count"] == 100

    def test_json_output_includes_error(self, capsys):
        """JSON output includes error field from MetricResult."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "mean",
                "column": "values",
                "value": MetricResult(
                    value=None, error="Division by zero: empty dataset"
                ),
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.JSON)

        captured = capsys.readouterr()
        json_output = json.loads(captured.out)

        assert len(json_output) == 1
        assert json_output[0]["error"] == "Division by zero: empty dataset"
        assert json_output[0]["value"] is None

    def test_json_output_includes_metadata(self, capsys):
        """JSON output preserves metadata fields."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "pearson_r",
                "column": None,
                "value": MetricResult(value=0.85),
                "target_column": "price",
                "predictor_column": "age",
                "slice_id": 3,
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.JSON)

        captured = capsys.readouterr()
        json_output = json.loads(captured.out)

        assert len(json_output) == 1
        row = json_output[0]
        assert row["target_column"] == "price"
        assert row["predictor_column"] == "age"
        assert row["slice_id"] == 3

    def test_json_output_to_file(self):
        """JSON output writes to file with details preserved."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "results.json"

            results = [
                {
                    "analysis_task": "task1",
                    "metric": "row_count",
                    "column": None,
                    "value": MetricResult(value=100, details={"source": "database"}),
                }
            ]

            df = results_to_dataframe(results)
            output_results(df, format=OutputFormat.JSON, output_path=str(output_path))

            # Read back and verify
            json_data = json.loads(output_path.read_text())
            assert len(json_data) == 1
            assert "details" in json_data[0]


class TestCSVOutputWithMetricResult:
    """Tests for CSV output with MetricResult details and metadata."""

    def test_csv_output_includes_details_column(self, capsys):
        """CSV output includes details column with JSON string."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "stats",
                "column": "age",
                "value": MetricResult(
                    value=42.5,
                    details={"mean": 42.5, "std": 10.2},
                ),
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.CSV)

        captured = capsys.readouterr()
        csv_lines = captured.out.strip().split("\n")

        # Check header
        header = csv_lines[0]
        assert "details" in header

        # Check data row
        assert len(csv_lines) == 2
        data_row = csv_lines[1]
        # Details should be quoted JSON string in CSV
        assert "mean" in data_row  # JSON content present

    def test_csv_output_includes_error_column(self, capsys):
        """CSV output includes error column when present."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "mean",
                "column": "values",
                "value": MetricResult(value=None, error="Division by zero"),
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.CSV)

        captured = capsys.readouterr()
        csv_lines = captured.out.strip().split("\n")

        header = csv_lines[0]
        assert "error" in header

        data_row = csv_lines[1]
        assert "Division by zero" in data_row

    def test_csv_output_includes_metadata_columns(self, capsys):
        """CSV output includes metadata columns."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "pearson_r",
                "column": None,
                "value": MetricResult(value=0.85),
                "target_column": "price",
                "slice_id": 3,
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.CSV)

        captured = capsys.readouterr()
        csv_lines = captured.out.strip().split("\n")

        header = csv_lines[0]
        assert "target_column" in header
        assert "slice_id" in header

    def test_csv_output_to_file(self):
        """CSV output writes to file with all columns."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "results.csv"

            results = [
                {
                    "analysis_task": "task1",
                    "metric": "row_count",
                    "column": None,
                    "value": MetricResult(value=100, details={"count": 100}),
                }
            ]

            df = results_to_dataframe(results)
            output_results(df, format=OutputFormat.CSV, output_path=str(output_path))

            # Read back and verify
            csv_content = output_path.read_text()
            assert "details" in csv_content
            assert "100" in csv_content

    def test_csv_handles_missing_details(self, capsys):
        """CSV handles rows without details field gracefully."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "row_count",
                "column": None,
                "value": 100,  # Legacy scalar, no details
            }
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.CSV)

        captured = capsys.readouterr()
        # Should not crash, just omit details column if not present
        assert captured.out  # Some output produced


class TestMixedResultsOutput:
    """Tests for output with mixed MetricResult and legacy values."""

    def test_json_mixed_results(self, capsys):
        """JSON handles mix of MetricResult and legacy values."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "with_details",
                "column": None,
                "value": MetricResult(value=100, details={"info": "test"}),
            },
            {
                "analysis_task": "task1",
                "metric": "legacy_scalar",
                "column": "age",
                "value": 42,
            },
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.JSON)

        captured = capsys.readouterr()
        json_output = json.loads(captured.out)

        assert len(json_output) == 2
        # First has details
        assert "details" in json_output[0]
        # Second may not have details (depends on DataFrame schema)

    def test_csv_mixed_results(self, capsys):
        """CSV handles mix of MetricResult and legacy values."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "with_details",
                "column": None,
                "value": MetricResult(value=100, details={"info": "test"}),
            },
            {
                "analysis_task": "task1",
                "metric": "legacy_scalar",
                "column": "age",
                "value": 42,
            },
        ]

        df = results_to_dataframe(results)
        output_results(df, format=OutputFormat.CSV)

        captured = capsys.readouterr()
        csv_output = captured.out

        # Should produce valid CSV
        lines = csv_output.strip().split("\n")
        assert len(lines) >= 2  # Header + at least one data row


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
