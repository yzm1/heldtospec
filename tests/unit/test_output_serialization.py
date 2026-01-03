"""Tests for output serialization module."""

import json

import polars as pl
import pytest

from quivra.cli.output import _serialize_value, results_to_dataframe
from quivra.metric_result import MetricResult


class TestResultsToDataFrame:
    """Tests for results_to_dataframe function."""

    def test_results_to_dataframe_with_metric_result(self):
        """Result dict with MetricResult value produces proper DataFrame."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "row_count",
                "column": None,
                "value": MetricResult(
                    value=100, details={"count": 100, "source": "db"}
                ),
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        assert df["value"][0] == 100
        assert "details" in df.columns
        # Details should be JSON string
        details_dict = json.loads(df["details"][0])
        assert details_dict["count"] == 100
        assert details_dict["source"] == "db"

    def test_results_to_dataframe_with_metric_result_error(self):
        """MetricResult with error field includes error in DataFrame."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "mean",
                "column": "values",
                "value": MetricResult(value=None, error="Division by zero"),
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        assert df["value"][0] is None
        assert "error" in df.columns
        assert df["error"][0] == "Division by zero"

    def test_results_to_dataframe_with_legacy_scalar(self):
        """Legacy result with scalar value works correctly."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "row_count",
                "column": None,
                "value": 42,
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        assert df["value"][0] == 42
        assert "details" not in df.columns  # No details for legacy scalar

    def test_results_to_dataframe_with_legacy_dict(self):
        """Legacy dict value gets serialized to JSON string."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "stats",
                "column": "age",
                "value": {"mean": 42.5, "std": 10.2},
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        value_str = df["value"][0]
        assert isinstance(value_str, str)
        parsed = json.loads(value_str)
        assert parsed["mean"] == 42.5
        assert parsed["std"] == 10.2

    def test_results_to_dataframe_mixed_results(self):
        """Mix of MetricResult and legacy values processed correctly."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "row_count",
                "column": None,
                "value": MetricResult(value=100),
            },
            {
                "analysis_task": "task1",
                "metric": "null_pct",
                "column": "name",
                "value": 5.5,  # Legacy scalar
            },
            {
                "analysis_task": "task1",
                "metric": "stats",
                "column": "age",
                "value": {"mean": 30},  # Legacy dict
            },
        ]

        df = results_to_dataframe(results)

        assert len(df) == 3
        # When mixed types exist, Polars may cast to string for consistency
        # Just verify the values are present in some form
        assert df["value"][0] in [100, "100"]  # MetricResult
        assert df["value"][1] in [5.5, "5.5"]  # Legacy scalar
        assert isinstance(df["value"][2], str)  # Legacy dict as JSON

    def test_results_to_dataframe_empty(self):
        """Empty results list returns empty DataFrame with schema."""
        df = results_to_dataframe([])

        assert len(df) == 0
        assert "analysis_task" in df.columns
        assert "metric" in df.columns
        assert "column" in df.columns
        assert "value" in df.columns

    def test_results_to_dataframe_column_order(self):
        """Columns appear in expected order."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "row_count",
                "column": None,
                "value": MetricResult(value=100, details={"foo": "bar"}, error=None),
                "slice_id": 1,
                "extra_field": "metadata",
            }
        ]

        df = results_to_dataframe(results)

        # Primary columns first
        cols = df.columns
        assert cols[0] == "analysis_task"
        assert cols[1] == "metric"
        assert cols[2] == "column"
        assert cols[3] == "value"

        # Optional columns (details, error) come next
        assert "details" in cols
        # Metadata columns come after
        assert "slice_id" in cols
        assert "extra_field" in cols

    def test_results_to_dataframe_with_metadata(self):
        """Results with additional metadata fields preserve all fields."""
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

        assert len(df) == 1
        assert df["value"][0] == 0.85
        assert df["target_column"][0] == "price"
        assert df["predictor_column"][0] == "age"
        assert df["slice_id"][0] == 3

    def test_results_to_dataframe_none_value(self):
        """None values are preserved."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "mean",
                "column": "empty",
                "value": None,
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        assert df["value"][0] is None

    def test_results_to_dataframe_boolean_value(self):
        """Boolean values are preserved."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "is_valid",
                "column": "data",
                "value": True,
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        assert df["value"][0] is True

    def test_results_to_dataframe_string_value(self):
        """String values are preserved."""
        results = [
            {
                "analysis_task": "task1",
                "metric": "status",
                "column": None,
                "value": "complete",
            }
        ]

        df = results_to_dataframe(results)

        assert len(df) == 1
        assert df["value"][0] == "complete"


class TestSerializeValue:
    """Tests for _serialize_value helper function."""

    def test_serialize_scalar_int(self):
        """Scalar int returned as-is."""
        assert _serialize_value(42, "test") == 42

    def test_serialize_scalar_float(self):
        """Scalar float returned as-is."""
        assert _serialize_value(3.14, "test") == 3.14

    def test_serialize_scalar_bool(self):
        """Scalar bool returned as-is."""
        assert _serialize_value(True, "test") is True

    def test_serialize_scalar_none(self):
        """None returned as-is."""
        assert _serialize_value(None, "test") is None

    def test_serialize_scalar_string(self):
        """String returned as-is."""
        assert _serialize_value("hello", "test") == "hello"

    def test_serialize_dict(self):
        """Dict serialized to JSON string."""
        value = {"a": 1, "b": 2}
        result = _serialize_value(value, "test")
        assert isinstance(result, str)
        assert json.loads(result) == value

    def test_serialize_list(self):
        """List serialized to JSON string."""
        value = [1, 2, 3]
        result = _serialize_value(value, "test")
        assert isinstance(result, str)
        assert json.loads(result) == value

    def test_serialize_non_json_dict(self):
        """Non-JSON-serializable dict falls back to str()."""

        class NonSerializable:
            pass

        value = {"obj": NonSerializable()}
        result = _serialize_value(value, "test")
        assert isinstance(result, str)
        # Should contain str representation
        assert "obj" in result

    def test_serialize_custom_object(self):
        """Custom object falls back to str()."""

        class CustomType:
            def __repr__(self):
                return "CustomType()"

        value = CustomType()
        result = _serialize_value(value, "test")
        assert result == "CustomType()"

    def test_serialize_nested_dict(self):
        """Nested dict serialized correctly."""
        value = {"a": {"b": {"c": 123}}}
        result = _serialize_value(value, "test")
        assert isinstance(result, str)
        assert json.loads(result) == value


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
