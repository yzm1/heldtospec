# tests/unit/test_metric_result.py
"""Tests for MetricResult dataclass."""

import json

from heldtospec.metric_result import MetricResult


def test_metric_result_simple_value():
    """Test MetricResult with simple scalar value."""
    result = MetricResult(value=42.5)

    assert result.value == 42.5
    assert result.details == {}
    assert result.error is None
    assert result.metadata == {}


def test_metric_result_with_details():
    """Test MetricResult with details dictionary."""
    result = MetricResult(value=95.5, details={"mean": 95.5, "std": 2.3, "count": 100})

    assert result.value == 95.5
    assert result.details == {"mean": 95.5, "std": 2.3, "count": 100}
    assert result.error is None


def test_metric_result_with_error():
    """Test MetricResult with error message."""
    result = MetricResult(value=None, error="Division by zero: empty dataset")

    assert result.value is None
    assert result.error == "Division by zero: empty dataset"
    assert result.details == {}


def test_metric_result_with_metadata():
    """Test MetricResult with execution metadata."""
    result = MetricResult(
        value=100, metadata={"execution_time_ms": 45, "warnings": ["deprecated API"]}
    )

    assert result.value == 100
    assert result.metadata == {"execution_time_ms": 45, "warnings": ["deprecated API"]}


def test_to_output_row_simple():
    """Test to_output_row with simple value."""
    result = MetricResult(value=42.5)
    row = result.to_output_row()

    assert row == {"value": 42.5}


def test_to_output_row_with_details():
    """Test to_output_row with details (JSON-serialized)."""
    result = MetricResult(value=100, details={"mean": 100, "count": 10})
    row = result.to_output_row()

    assert row["value"] == 100
    assert "details" in row
    # Details should be JSON string
    assert isinstance(row["details"], str)
    details_parsed = json.loads(row["details"])
    assert details_parsed == {"mean": 100, "count": 10}


def test_to_output_row_with_error():
    """Test to_output_row with error message."""
    result = MetricResult(value=None, error="Calculation failed")
    row = result.to_output_row()

    assert row["value"] is None
    assert row["error"] == "Calculation failed"


def test_to_output_row_complete():
    """Test to_output_row with all fields populated."""
    result = MetricResult(
        value=50.0, details={"info": "test"}, error="Warning: low sample size"
    )
    row = result.to_output_row()

    assert row["value"] == 50.0
    assert "details" in row
    assert row["error"] == "Warning: low sample size"


def test_from_legacy_metric_result():
    """Test from_legacy with an existing MetricResult."""
    original = MetricResult(value=42, details={"test": "data"})
    result = MetricResult.from_legacy(original)

    # Should return the same instance
    assert result is original


def test_from_legacy_scalar_int():
    """Test from_legacy with integer."""
    result = MetricResult.from_legacy(42)

    assert result.value == 42
    assert result.details == {}
    assert result.error is None


def test_from_legacy_scalar_float():
    """Test from_legacy with float."""
    result = MetricResult.from_legacy(42.5)

    assert result.value == 42.5
    assert result.details == {}


def test_from_legacy_scalar_bool():
    """Test from_legacy with boolean."""
    result = MetricResult.from_legacy(True)

    assert result.value is True
    assert result.details == {}


def test_from_legacy_scalar_none():
    """Test from_legacy with None."""
    result = MetricResult.from_legacy(None)

    assert result.value is None
    assert result.details == {}


def test_from_legacy_dict_with_numeric():
    """Test from_legacy with dict containing numeric values."""
    raw_dict = {"mean": 95.5, "std": 2.3, "count": 100}
    result = MetricResult.from_legacy(raw_dict)

    # First numeric value becomes primary
    assert result.value == 95.5
    # Entire dict stored as details
    assert result.details == raw_dict


def test_from_legacy_dict_no_numeric():
    """Test from_legacy with dict containing no numeric values."""
    raw_dict = {"status": "ok", "message": "completed"}
    result = MetricResult.from_legacy(raw_dict)

    assert result.value is None
    assert result.details == raw_dict


def test_from_legacy_dict_mixed_types():
    """Test from_legacy with dict containing mixed types."""
    raw_dict = {"name": "test", "score": 87.5, "passed": True}
    result = MetricResult.from_legacy(raw_dict)

    # First numeric value (score) becomes primary
    assert result.value == 87.5
    assert result.details == raw_dict


def test_from_legacy_string():
    """Test from_legacy with string value."""
    result = MetricResult.from_legacy("some string value")

    assert result.value == "some string value"
    assert not result.details


def test_from_legacy_list():
    """Test from_legacy with list value."""
    result = MetricResult.from_legacy([1, 2, 3])

    assert result.value is None
    assert result.details == {"raw": "[1, 2, 3]"}


def test_from_legacy_custom_object():
    """Test from_legacy with custom object."""

    class CustomObject:
        def __str__(self):
            return "CustomObject(data=42)"

    obj = CustomObject()
    result = MetricResult.from_legacy(obj)

    assert result.value is None
    assert result.details == {"raw": "CustomObject(data=42)"}


def test_from_legacy_dict_preserves_order():
    """Test that from_legacy uses first numeric value in dict."""
    # In Python 3.7+, dicts preserve insertion order
    raw_dict = {"count": 100, "mean": 95.5, "min": 80}
    result = MetricResult.from_legacy(raw_dict)

    # First numeric value (count=100) should be primary
    assert result.value == 100
    assert result.details == raw_dict


def test_metric_result_none_value_allowed():
    """Test that None is a valid value (for metrics that can't compute)."""
    result = MetricResult(value=None)

    assert result.value is None
    row = result.to_output_row()
    assert row["value"] is None


def test_metric_result_zero_value():
    """Test that zero is a valid value."""
    result = MetricResult(value=0)

    assert result.value == 0
    row = result.to_output_row()
    assert row["value"] == 0


def test_metric_result_negative_value():
    """Test that negative values are supported."""
    result = MetricResult(value=-42.5)

    assert result.value == -42.5
    row = result.to_output_row()
    assert row["value"] == -42.5


def test_details_json_serialization():
    """Test that complex details are properly JSON-serialized."""
    result = MetricResult(
        value=100,
        details={
            "nested": {"key": "value"},
            "list": [1, 2, 3],
            "bool": True,
            "null": None,
        },
    )
    row = result.to_output_row()

    details_str = row["details"]
    details_parsed = json.loads(details_str)

    assert details_parsed["nested"] == {"key": "value"}
    assert details_parsed["list"] == [1, 2, 3]
    assert details_parsed["bool"] is True
    assert details_parsed["null"] is None


# --- to_output_row must always produce valid JSON --------------------------


def test_docstrings_are_accurate():
    """The from_legacy docstring documented the opposite of the code.

    It claimed a string input yields value=None and details={'raw': ...}, but
    `str` is in the scalar tuple, so the string becomes the value. Two of ten
    doctests failed. Running them here keeps the examples honest.
    """
    import doctest

    import heldtospec.metric_result as mod

    results = doctest.testmod(mod, verbose=False)
    assert results.failed == 0, f"{results.failed} doctest(s) failed in {mod.__name__}"


def test_non_finite_details_serialise_to_valid_json():
    """json.dumps emits bare Infinity/NaN, which is not valid JSON."""
    import json

    def reject(_c):
        raise ValueError("non-standard JSON constant")

    row = MetricResult(value=1.0, details={"ratio": float("inf")}).to_output_row()
    json.loads(row["details"], parse_constant=reject)


def test_unserialisable_details_do_not_raise():
    """A custom metric may put a datetime or set in details.

    Previously an unguarded json.dumps raised TypeError, taking down the whole
    DataFrame build rather than degrading that one field.
    """
    import datetime

    for obj in (datetime.datetime(2026, 1, 1), {1, 2}, object()):
        row = MetricResult(value=1, details={"x": obj}).to_output_row()
        assert isinstance(row["details"], str)


def test_ordinary_details_round_trip_unchanged():
    import json

    details = {"mean": 95.5, "count": 100, "name": "x"}
    row = MetricResult(value=95.5, details=details).to_output_row()
    assert json.loads(row["details"]) == details


def test_string_metric_value_is_kept_as_the_value():
    """Regression for the behaviour the docstring got wrong."""
    result = MetricResult.from_legacy("most_common_category")
    assert result.value == "most_common_category"
    assert result.details == {}
