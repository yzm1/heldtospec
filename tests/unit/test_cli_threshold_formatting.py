# tests/unit/test_cli_threshold_formatting.py
"""Tests for threshold violation formatting in CLI output."""

from io import StringIO

from rich.console import Console

from heldtospec.cli.errors import (
    format_threshold_violation,
    print_threshold_violations,
)
from heldtospec.evaluator import ThresholdViolation


def test_format_threshold_violation_max():
    """Test formatting of max threshold violation."""
    violation = ThresholdViolation(
        metric="column_null_percentage",
        column="user_id",
        value=0.15,
        threshold_type="max",
        threshold=0.05,
    )

    result = format_threshold_violation(violation)

    assert "column_null_percentage" in result
    assert "user_id" in result
    assert "0.15" in result
    assert "0.05" in result
    assert "max" in result
    assert ">" in result


def test_format_threshold_violation_min():
    """Test formatting of min threshold violation."""
    violation = ThresholdViolation(
        metric="row_count",
        column=None,
        value=500,
        threshold_type="min",
        threshold=1000,
    )

    result = format_threshold_violation(violation)

    assert "row_count" in result
    assert "500" in result
    assert "1000" in result
    assert "min" in result
    assert "<" in result


def test_format_threshold_violation_no_column():
    """Test formatting when column is None (global metric)."""
    violation = ThresholdViolation(
        metric="dataset_completeness",
        column=None,
        value=0.7,
        threshold_type="min",
        threshold=0.95,
    )

    result = format_threshold_violation(violation)

    assert "dataset_completeness" in result
    assert "0.7" in result
    assert "0.95" in result
    # Should not include "in column" when column is None
    assert "column 'None'" not in result


def test_print_threshold_violations_empty():
    """Test that empty violations list prints nothing."""
    # Capture stderr output
    string_io = StringIO()
    console = Console(file=string_io, stderr=True, force_terminal=True, width=120)

    # Temporarily replace the global console
    import heldtospec.cli.errors as errors_module

    original_console = errors_module.console
    errors_module.console = console

    try:
        print_threshold_violations([])
        output = string_io.getvalue()
        assert output == ""
    finally:
        errors_module.console = original_console


def test_print_threshold_violations_single():
    """Test printing a single threshold violation."""
    violations = [
        ThresholdViolation(
            metric="column_mean",
            column="revenue",
            value=50.0,
            threshold_type="min",
            threshold=100.0,
        )
    ]

    # Capture stderr output
    string_io = StringIO()
    console = Console(
        file=string_io, stderr=True, force_terminal=False, width=120
    )  # force_terminal=False for plain text

    import heldtospec.cli.errors as errors_module

    original_console = errors_module.console
    errors_module.console = console

    try:
        print_threshold_violations(violations)
        output = string_io.getvalue()

        assert "1 Threshold Violation" in output
        assert "column_mean" in output
        assert "revenue" in output
        assert "50.0" in output
        assert "100.0" in output
    finally:
        errors_module.console = original_console


def test_print_threshold_violations_multiple():
    """Test printing multiple threshold violations with table format."""
    violations = [
        ThresholdViolation(
            metric="column_null_percentage",
            column="user_id",
            value=0.15,
            threshold_type="max",
            threshold=0.05,
        ),
        ThresholdViolation(
            metric="row_count",
            column=None,
            value=500,
            threshold_type="min",
            threshold=1000,
        ),
        ThresholdViolation(
            metric="column_mean",
            column="revenue",
            value=10.5,
            threshold_type="min",
            threshold=50.0,
        ),
    ]

    string_io = StringIO()
    console = Console(
        file=string_io, stderr=True, force_terminal=False, width=120
    )  # force_terminal=False for plain text

    import heldtospec.cli.errors as errors_module

    original_console = errors_module.console
    errors_module.console = console

    try:
        print_threshold_violations(violations)
        output = string_io.getvalue()

        assert "3 Threshold Violation" in output
        assert "column_null_percentage" in output
        assert "row_count" in output
        assert "column_mean" in output
        assert "user_id" in output
        assert "revenue" in output
        assert "Tip:" in output or "tip:" in output.lower()
    finally:
        errors_module.console = original_console


def test_threshold_violation_visual_indicators():
    """Test that visual indicators (arrows, colors) are used correctly."""
    max_violation = ThresholdViolation(
        metric="error_rate",
        column="api_requests",
        value=0.15,
        threshold_type="max",
        threshold=0.01,
    )

    min_violation = ThresholdViolation(
        metric="success_rate",
        column="transactions",
        value=0.85,
        threshold_type="min",
        threshold=0.95,
    )

    max_result = format_threshold_violation(max_violation)
    min_result = format_threshold_violation(min_violation)

    # Check that different symbols/indicators are used
    assert "↑" in max_result or "exceeds" in max_result.lower()
    assert "↓" in min_result or "below" in min_result.lower()
