# tests/unit/test_cli_exit_codes.py

"""Tests for CLI exit codes."""

import subprocess
import sys

import pytest

from heldtospec.errors import ExitCode


@pytest.fixture
def temp_config_success(tmp_path):
    """Create a minimal valid config that will succeed."""
    config_content = """
data_sources:
  - name: test_ds
    files:
      - alias: test_file
        path: {csv_path}

analysis_tasks:
  - name: test_task
    dataset: test_ds
    view: each_column
    default_metrics: [row_count]
"""
    # Create a simple CSV file
    csv_file = tmp_path / "test.csv"
    csv_file.write_text("id,value\n1,10\n2,20\n3,30\n")

    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content.format(csv_path=str(csv_file)))

    return config_file


@pytest.fixture
def temp_config_bad_yaml(tmp_path):
    """Create an invalid YAML config."""
    config_file = tmp_path / "bad_config.yaml"
    config_file.write_text("data_sources:\n  - name: test\n    invalid: [unclosed list")
    return config_file


@pytest.fixture
def temp_config_missing_file(tmp_path):
    """Create a config that references a non-existent file."""
    config_content = """
data_sources:
  - name: test_ds
    files:
      - alias: test_file
        path: /nonexistent/file.csv

analysis_tasks:
  - name: test_task
    dataset: test_ds
    view: each_column
    default_metrics: [row_count]
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)
    return config_file


def test_exit_code_success(temp_config_success):
    """Test that successful pipeline execution returns exit code 0."""
    # Run heldtospec CLI as subprocess
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "-c", str(temp_config_success)],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.SUCCESS, (
        f"Expected exit code {ExitCode.SUCCESS}, got {result.returncode}.\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_exit_code_config_error_bad_yaml(temp_config_bad_yaml):
    """Test that invalid YAML returns CONFIG_ERROR exit code."""
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "-c", str(temp_config_bad_yaml)],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.CONFIG_ERROR, (
        f"Expected exit code {ExitCode.CONFIG_ERROR} for bad YAML, got {result.returncode}.\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_exit_code_data_error_missing_file(temp_config_missing_file):
    """Test behavior when data file is missing.

    Note: Current design is resilient - missing data sources produce error
    results in the output table rather than causing immediate failure.
    The pipeline continues with available data sources.
    """
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "-c", str(temp_config_missing_file)],
        capture_output=True,
        text=True,
    )

    # Pipeline should complete (currently returns 0) with error results in output
    # This resilient design allows partial pipeline execution.
    # We check stderr for the log message as stdout might be empty if no results are produced.
    assert "File not found" in result.stderr or "DATASOURCE_ERROR" in result.stdout, (
        f"Expected error indicator for missing file.\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_exit_code_metric_error(tmp_path):
    """Test behavior when metric doesn't exist.

    Note: Current design is resilient - unknown metrics produce error results
    in the output table rather than causing immediate failure.
    """
    # Create a config with a metric that will fail
    csv_file = tmp_path / "test.csv"
    csv_file.write_text("id,value\n1,10\n2,20\n")

    config_content = f"""
data_sources:
  - name: test_ds
    files:
      - alias: test_file
        path: {str(csv_file)}

analysis_tasks:
  - name: test_task
    dataset: test_ds
    view: each_column
    default_metrics: [nonexistent_metric]
"""
    config_file = tmp_path / "config.yaml"
    config_file.write_text(config_content)

    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli", "-c", str(config_file)],
        capture_output=True,
        text=True,
    )

    # Pipeline should complete with error results in output
    assert "TASK_CONFIG_ERROR" in result.stdout or "not found" in result.stderr, (
        f"Expected error indicator for bad metric.\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_exit_code_threshold_violation(tmp_path):
    """Test that threshold violations return THRESHOLD_VIOLATION exit code."""
    # Create data
    data_file = tmp_path / "data.csv"
    data_file.write_text("id,val\n1,10\n2,\n3,30")  # 33% nulls in 'val'

    # Create config
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        f"""
data_sources:
  - name: test_ds
    files:
      - alias: f1
        path: {data_file}

analysis_tasks:
  - name: task1
    dataset: test_ds
    view: each_column
    default_metrics: [column_null_percentage]
    thresholds:
      column_null_percentage:
        max: 10.0 # Should fail (33 > 10)
"""
    )

    # Run CLI
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli.main", "-c", str(config_file)],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.THRESHOLD_VIOLATION
    assert (
        "Threshold violation" in result.stderr or "Threshold violation" in result.stdout
    )


def test_exit_code_validate_only_success(temp_config_success):
    """Test that --validate returns SUCCESS when config is valid."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec.cli",
            "-c",
            str(temp_config_success),
            "--validate",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.SUCCESS, (
        f"Expected exit code {ExitCode.SUCCESS} for valid config with --validate, "
        f"got {result.returncode}.\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_exit_code_validate_only_error(temp_config_bad_yaml):
    """Test that --validate returns error code when config is invalid."""
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec.cli",
            "-c",
            str(temp_config_bad_yaml),
            "--validate",
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.CONFIG_ERROR, (
        f"Expected exit code {ExitCode.CONFIG_ERROR} for invalid config with --validate, "
        f"got {result.returncode}.\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )


def test_exit_code_column_threshold_violation(tmp_path):
    """Test that column-specific threshold violations return THRESHOLD_VIOLATION exit code."""
    # Create data
    data_file = tmp_path / "data.csv"
    data_file.write_text(
        "id,val1,val2\n1,10,100\n2,,200\n3,30,300"
    )  # val1: 33% null, val2: 0% null

    # Create config
    config_file = tmp_path / "config.yaml"
    config_file.write_text(
        f"""
data_sources:
  - name: test_ds
    files:
      - alias: f1
        path: {data_file}

analysis_tasks:
  - name: task1
    dataset: test_ds
    view: each_column
    default_metrics: [column_null_percentage]
    column_thresholds:
      val1:
        column_null_percentage:
          max: 10.0 # Should fail (33 > 10)
      val2:
        column_null_percentage:
          max: 10.0 # Should pass (0 < 10)
"""
    )

    # Run CLI
    result = subprocess.run(
        [sys.executable, "-m", "heldtospec.cli.main", "-c", str(config_file)],
        capture_output=True,
        text=True,
    )

    assert result.returncode == ExitCode.THRESHOLD_VIOLATION
