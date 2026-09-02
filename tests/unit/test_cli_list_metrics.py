"""Tests for --list-metrics CLI command."""

import subprocess
import sys

from heldtospec.errors import ExitCode


def test_list_metrics_exit_code():
    """Test that --list-metrics returns exit code 0."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.SUCCESS, (
        f"Expected exit code 0, got {result.returncode}.\nstderr: {result.stderr}"
    )


def test_list_metrics_shows_metric_names():
    """Test that --list-metrics displays metric names."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    # Should show some known built-in metrics
    known_metrics = ["row_count", "column_null_percentage", "column_mean"]
    output = result.stdout + result.stderr

    for metric in known_metrics:
        assert metric in output, (
            f"Expected metric '{metric}' in output.\nOutput: {output}"
        )


def test_list_metrics_shows_descriptions():
    """Test that --list-metrics displays metric descriptions."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    output = result.stdout + result.stderr

    # Should contain description-related content
    assert "Description" in output or "description" in output.lower(), (
        f"Expected description header in output.\nOutput: {output}"
    )


def test_list_metrics_shows_total_count():
    """Test that --list-metrics displays total metric count."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    output = result.stdout + result.stderr

    # Should show total count
    assert "Total:" in output or "total" in output.lower(), (
        f"Expected total count in output.\nOutput: {output}"
    )

    # Should mention metrics count
    assert "metric" in output.lower(), f"Expected 'metric' in output.\nOutput: {output}"


def test_list_metrics_shows_capabilities():
    """Test that --list-metrics displays capability information."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    output = result.stdout + result.stderr

    # Should have capabilities header or content
    assert "Capabilities" in output or "capabilities" in output.lower(), (
        f"Expected capabilities information in output.\nOutput: {output}"
    )


def test_list_metrics_shows_metric_input_shapes():
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    output = result.stdout + result.stderr
    assert "Input" in output
    assert "slice" in output
    assert "predictor_target" in output


def test_list_metrics_no_config_required():
    """Test that --list-metrics works without config file."""
    # Should not require -c flag
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.SUCCESS, (
        f"--list-metrics should work without config file.\n"
        f"Exit code: {result.returncode}\n"
        f"stderr: {result.stderr}"
    )


def test_list_metrics_rich_formatting():
    """Test that --list-metrics uses rich formatting (table borders)."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    output = result.stdout + result.stderr

    # Rich tables use box drawing characters
    # Check for common table formatting characters
    has_formatting = any(char in output for char in ["┃", "━", "│", "─", "|", "+", "-"])

    assert has_formatting, f"Expected table formatting in output.\nOutput: {output}"


def test_list_metrics_sorted_alphabetically():
    """Test that metrics are listed in alphabetical order."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "--list-metrics"],
        capture_output=True,
        text=True,
    )

    output = result.stdout + result.stderr

    # Check that known metrics appear in order
    # AdoptionCategoryCheck should come before column_mean alphabetically
    adoption_pos = output.find("AdoptionCategoryCheck")
    column_mean_pos = output.find("column_mean")

    if adoption_pos != -1 and column_mean_pos != -1:
        assert adoption_pos < column_mean_pos, "Metrics should be sorted alphabetically"
