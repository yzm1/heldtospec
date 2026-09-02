"""Tests for rich error formatting module."""

from heldtospec.cli.errors import (
    HeldToSpecUserError,
    format_config_error,
    format_data_error,
    format_metric_error,
    print_error,
    suggest_similar,
)


def test_suggest_similar_finds_close_match():
    """Test fuzzy matching finds similar strings."""
    options = ["column_mean", "column_median", "column_std"]

    # Close typo
    assert suggest_similar("column_men", options) == "column_mean"
    assert suggest_similar("colum_mean", options) == "column_mean"

    # Too different, no match
    assert suggest_similar("totally_different", options) is None


def test_suggest_similar_empty_options():
    """Test suggest_similar handles empty options list."""
    assert suggest_similar("anything", []) is None


def test_suggest_similar_cutoff_threshold():
    """Test suggestion requires minimum similarity."""
    options = ["very_long_metric_name"]

    # Too different - below cutoff
    assert suggest_similar("short", options) is None


def test_format_config_error_full():
    """Test config error formatting with all fields."""
    error = format_config_error(
        message="Invalid metric name",
        config_path="config.yaml",
        config_key="analysis_tasks[0].metric_name",
        suggestion="Check spelling",
    )

    assert error.title == "Configuration Error"
    assert error.message == "Invalid metric name"
    assert "config.yaml" in error.location
    assert "analysis_tasks[0].metric_name" in error.location
    assert error.suggestion == "Check spelling"


def test_format_config_error_minimal():
    """Test config error with only message."""
    error = format_config_error(message="Something went wrong")

    assert error.title == "Configuration Error"
    assert error.message == "Something went wrong"
    assert error.location is None
    assert error.suggestion is None


def test_format_metric_error_with_suggestions():
    """Test metric error auto-generates suggestions."""
    available = ["row_count", "column_mean", "column_null_percentage"]

    error = format_metric_error(
        metric_name="row_cont",  # Typo
        message="Metric 'row_cont' not found",
        available_metrics=available,
    )

    assert error.title == "Metric Error"
    assert "row_cont" in error.message
    # The suggestion carries its own phrasing now: print_error renders it
    # verbatim, because most callers put an instruction here rather than a
    # typo correction, and the old hardcoded "Did you mean: <s>?" wrapper
    # produced "Did you mean: Check YAML syntax and file encoding?".
    assert error.suggestion == "Did you mean 'row_count'?"
    assert error.available_options == available


def test_format_metric_error_no_suggestion():
    """Test metric error when no good suggestion exists."""
    available = ["row_count", "column_mean"]

    error = format_metric_error(
        metric_name="totally_unknown",
        message="Metric not found",
        available_metrics=available,
    )

    assert error.suggestion is None  # Too different for suggestion
    assert error.available_options == available


def test_format_data_error():
    """Test data source error formatting."""
    error = format_data_error(
        message="File not found: data.csv",
        data_source="my_dataset",
        suggestion="Check file path exists",
    )

    assert error.title == "Data Source Error"
    assert "File not found" in error.message
    assert "my_dataset" in error.location
    assert "Check file path" in error.suggestion


def test_print_error_basic(capsys):
    """Test print_error outputs formatted panel."""
    error = HeldToSpecUserError(
        title="Test Error",
        message="Something went wrong",
    )

    print_error(error)

    captured = capsys.readouterr()
    # Should contain title and message (exact format depends on rich)
    assert "Test Error" in captured.err or "Test Error" in captured.out
    assert (
        "Something went wrong" in captured.err or "Something went wrong" in captured.out
    )


def test_print_error_with_all_fields(capsys):
    """Test print_error with location, suggestion, and options."""
    error = HeldToSpecUserError(
        title="Config Error",
        message="Invalid value",
        location="config.yaml:10",
        suggestion="Use 'row_count' instead",
        available_options=["row_count", "column_mean", "column_std"],
    )

    print_error(error)

    captured = capsys.readouterr()
    output = captured.err + captured.out

    assert "Config Error" in output
    assert "Invalid value" in output
    # Rich formatting may differ, but key content should be present
    assert "config.yaml" in output or "Location" in output


def test_print_error_many_options(capsys):
    """Test print_error truncates long option lists."""
    many_options = [f"metric_{i}" for i in range(20)]

    error = HeldToSpecUserError(
        title="Error",
        message="Test",
        available_options=many_options,
    )

    print_error(error)

    captured = capsys.readouterr()
    output = captured.err + captured.out

    # Should show count instead of listing all 20
    assert "20" in output or "options available" in output
