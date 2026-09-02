"""Tests for output serialization module."""

import json

import polars as pl
import pytest

from heldtospec.metric_result import MetricResult
from heldtospec.output.processing import _serialize_value, results_to_dataframe


class TestResultsToDataFrame:
    """Tests for results_to_dataframe function."""

    def test_results_to_dataframe_with_metric_result(self):
        """Result dict with MetricResult value produces proper DataFrame."""
        results = [
            {
                "task_name": "task1",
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
                "task_name": "task1",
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
                "task_name": "task1",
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
                "task_name": "task1",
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
                "task_name": "task1",
                "metric": "row_count",
                "column": None,
                "value": MetricResult(value=100),
            },
            {
                "task_name": "task1",
                "metric": "null_pct",
                "column": "name",
                "value": 5.5,  # Legacy scalar
            },
            {
                "task_name": "task1",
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
        assert "task_name" in df.columns
        assert "metric" in df.columns
        assert "column" in df.columns
        assert "value" in df.columns

    def test_results_to_dataframe_column_order(self):
        """Columns appear in expected order."""
        results = [
            {
                "task_name": "task1",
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
        assert cols[0] == "task_name"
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
                "task_name": "task1",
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
                "task_name": "task1",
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
                "task_name": "task1",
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
                "task_name": "task1",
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


class TestDetailsFromTheEvaluatorAreSerialised:
    """`--format csv` failed outright on any metric that returns details.

    There are two producers of an output record and they disagreed.
    `MetricResult.to_output_row()` JSON-encodes details - and that is the path
    every existing test in this file exercises. The *pipeline* does not use it:
    `evaluator._process_metric_result` unpacks the MetricResult itself and sets
    ``output["details"] = json_safe(result.details)``, which returns a **dict**.
    That dict reached Polars as a Struct::

        details  Struct({'numeric_looking': Int64, 'checked': Int64, ...})
        polars.exceptions.ComputeError: CSV format does not support nested data
        heldtospec.errors.ConfigError: Failed to write output: CSV format does not
            support nested data

    reproduced end to end with `heldtospec -c cfg --format csv` on a config using
    `type_mismatch_check`. So the tested producer was correct and the live one
    was not - the same shape as Finding 289.

    These tests use the **evaluator's** record shape deliberately, not
    `MetricResult`, because that is what production hands over.
    """

    def _evaluator_style_record(self, details=None, error=None):
        """What `_process_metric_result` actually produces: a scalar value and,
        alongside it, a raw dict for details."""
        row = {"task_name": "t", "metric": "type_mismatch_check", "column": "a"}
        if error:
            row["value"] = f"ERROR: {error}"
            row["error"] = error
        else:
            row["value"] = 66.66
        if details is not None:
            row["details"] = details
        return row

    def test_the_evaluator_really_emits_a_dict_not_a_string(self):
        """Guard: pin the assumption these tests are built on. If the evaluator
        starts JSON-encoding details itself (IC-80), this says so rather than
        the tests below quietly becoming vacuous."""
        from heldtospec.evaluator import _process_metric_result
        from heldtospec.metric_result import MetricResult

        record = _process_metric_result(
            "type_mismatch_check",
            "t",
            MetricResult(value=66.66, details={"a": 1}),
        )
        assert isinstance(record["details"], dict)

    def test_a_details_dict_becomes_a_string_column(self):
        from heldtospec.output.processing import results_to_dataframe

        df = results_to_dataframe(
            [self._evaluator_style_record(details={"checked": 3, "dtype": "String"})]
        )
        assert df.schema["details"] == pl.String

    def test_the_frame_can_be_written_as_csv(self):
        """The failure a user actually hit."""
        from heldtospec.output.processing import results_to_dataframe

        df = results_to_dataframe(
            [self._evaluator_style_record(details={"checked": 3, "dtype": "String"})]
        )
        csv = df.write_csv()
        assert "details" in csv.splitlines()[0]
        assert "checked" in csv

    def test_the_serialised_details_round_trip_as_json(self):
        import json

        from heldtospec.output.processing import results_to_dataframe

        original = {"numeric_looking": 2, "checked": 3, "dtype": "String"}
        df = results_to_dataframe([self._evaluator_style_record(details=original)])
        assert json.loads(df["details"][0]) == original

    def test_rows_with_different_details_keys_still_write_csv(self):
        """Mixed keys are the normal case - different metrics report different
        things. (This is also how my first probe misled me: with mixed keys
        Polars gave up on a Struct and inferred String, hiding the defect.)"""
        from heldtospec.output.processing import results_to_dataframe

        rows = [
            self._evaluator_style_record(details={"checked": 3}),
            self._evaluator_style_record(details={"denominator": 4, "unit": "%"}),
        ]
        df = results_to_dataframe(rows)
        assert df.schema["details"] == pl.String
        assert df.write_csv()

    def test_an_error_string_is_untouched(self):
        """The case that must stay quiet - `error` is already a string."""
        from heldtospec.output.processing import results_to_dataframe

        df = results_to_dataframe([self._evaluator_style_record(error="boom")])
        assert df.schema["error"] == pl.String
        assert df["error"][0] == "boom"

    def test_a_scalar_metadata_field_is_untouched(self):
        from heldtospec.output.processing import results_to_dataframe

        row = self._evaluator_style_record(details={"a": 1})
        row["duration_ms"] = 2.5
        row["scope"] = "each_column"
        df = results_to_dataframe([row])
        assert df["duration_ms"][0] == 2.5
        assert df["scope"][0] == "each_column"

    def test_a_list_valued_metadata_field_is_serialised_too(self):
        """The guard is on any complex field, not a hardcoded `details`."""
        from heldtospec.output.processing import results_to_dataframe

        row = self._evaluator_style_record()
        row["columns_seen"] = ["a", "b"]
        df = results_to_dataframe([row])
        assert df.schema["columns_seen"] == pl.String
        assert df.write_csv()

    def test_the_metric_result_path_is_unchanged(self):
        """The other producer must keep working identically."""
        import json

        from heldtospec.metric_result import MetricResult
        from heldtospec.output.processing import results_to_dataframe

        df = results_to_dataframe(
            [
                {
                    "task_name": "t",
                    "metric": "m",
                    "column": "a",
                    "value": MetricResult(value=1.0, details={"mean": 1.0}),
                }
            ]
        )
        assert df.schema["details"] == pl.String
        assert json.loads(df["details"][0]) == {"mean": 1.0}
