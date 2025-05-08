# tests/cli/test_cli_commands.py
import logging
import os
import shlex  # For safe command splitting
import subprocess  # Use subprocess instead of runpy
import sys
from pathlib import Path

import polars as pl
import pytest

# Import necessary components directly
# No need to import registry here anymore for the fixture
from quivra.log import logger

# --- Fixtures ---
# REMOVED manage_cli_test_metrics fixture - we rely on subprocess isolation


# --- Test Execution Helper ---
def run_cli_via_subprocess(args_list: list[str], cwd: Path | None = None):
    """
    Runs the Quivra CLI as a subprocess using 'python -m quivra.cli'.
    Captures stdout, stderr, and return code.
    """
    # Construct the command
    # Ensure using the same python executable that runs pytest
    python_executable = sys.executable
    command = [python_executable, "-m", "quivra.cli"] + args_list
    command_str = shlex.join(command)  # For logging safely
    print(
        f"[run_cli_via_subprocess] Running command: {command_str}, CWD: {cwd or Path.cwd()}"
    )

    process = subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=cwd,  # Execute in the specified directory (usually the temp dir with config/data)
        check=False,  # Don't raise exception on non-zero exit
        env=os.environ.copy(),  # Pass environment, crucial for PYTHONPATH if needed
    )

    print(f"[run_cli_via_subprocess] Exit Code: {process.returncode}")
    print(f"[run_cli_via_subprocess] STDOUT:\n{process.stdout}")
    print(f"[run_cli_via_subprocess] STDERR:\n{process.stderr}")

    return {
        "stdout": process.stdout,
        "stderr": process.stderr,
        "exit_code": process.returncode,
        "exception": None,  # subprocess doesn't raise Python exceptions this way
    }


# --- Test File/Config Fixtures (Mostly Unchanged, ensure REAL metric names) ---
@pytest.fixture
def test_files_dir(tmp_path):
    files_dir = tmp_path / "test_run_files"
    files_dir.mkdir()
    return files_dir


@pytest.fixture
def sample_csv_path_for_cli(test_files_dir):
    path = test_files_dir / "sample_cli.csv"
    df = pl.DataFrame({"id": [1, 2], "value": [10, 20]})
    df.write_csv(path)
    return path


@pytest.fixture
def valid_config_file_core(test_files_dir, sample_csv_path_for_cli):
    # Use REAL metric names now, assuming discovery works in subprocess
    cfg_content = f"""
datasets:
  - name: ds_core
    files: [{{alias: f_core, path: "{sample_csv_path_for_cli.name}"}}]
estimators:
  - name: est_core
    dataset: ds_core
    view: vertical-multi
    default_metrics: [data_exists_in_slice, row_count] # REAL NAMES
"""
    cfg_path = test_files_dir / "config_core.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


@pytest.fixture
def valid_config_file_plugin(test_files_dir, sample_csv_path_for_cli):
    # Use a real built-in metric
    cfg_content = f"""
datasets:
  - name: ds_plugin
    files: [{{alias: f_plugin, path: "{sample_csv_path_for_cli.name}"}}]
estimators:
  - name: est_plugin
    dataset: ds_plugin
    view: vertical-multi
    default_metrics: [column_mean] # Use a real built-in metric
"""
    cfg_path = test_files_dir / "config_plugin.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


@pytest.fixture
def config_file_fail_metric(test_files_dir, sample_csv_path_for_cli):
    # Use a non-existent metric name
    cfg_content = f"""
datasets:
  - name: ds_fail
    files: [{{alias: f_fail, path: "{sample_csv_path_for_cli.name}"}}]
estimators:
  - name: est_fail
    dataset: ds_fail
    view: vertical-multi
    default_metrics: [this_metric_should_not_exist_ever]
"""
    cfg_path = test_files_dir / "config_fail.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


# --- Test Cases ---


def test_cli_version():
    result = run_cli_via_subprocess(["--version"])
    assert result["exit_code"] == 0
    assert "quivra 0.4.0" in result["stdout"]


def test_cli_list_metrics():
    # Relies on REAL discovery running correctly in the subprocess
    result = run_cli_via_subprocess(["--list-metrics"])
    print("--- test_cli_list_metrics ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    # Check output based on the successful manual run
    assert "Available Metrics" in result["stdout"]
    assert "data_exists_in_slice" in result["stdout"]
    assert "row_count" in result["stdout"]
    assert "column_mean" in result["stdout"]
    assert "AdoptionCategoryCheck" in result["stdout"]


def test_cli_validate_only(valid_config_file_core, caplog):
    # caplog won't capture logs from subprocess, test relies on exit code/stderr
    result = run_cli_via_subprocess(
        ["-c", valid_config_file_core.name, "--validate-only"],
        cwd=valid_config_file_core.parent,
    )
    print("--- test_cli_validate_only ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    # Check stdout/stderr for success indication if needed, but exit code is primary
    # We might need to check logs differently if validation logs are crucial


def test_cli_simple_run_console_core_metric(valid_config_file_core):
    result = run_cli_via_subprocess(
        ["-c", valid_config_file_core.name], cwd=valid_config_file_core.parent
    )
    print("--- test_cli_simple_run_console_core_metric ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "est_core" in result["stdout"]
    assert "data_exists_in_slice" in result["stdout"]
    assert "row_count" in result["stdout"]
    # Check the output table format (adjust if tabulate format changes)
    assert (
        "| data_exists_in_slice |          1 |" in result["stdout"]
        or "| data_exists_in_slice |       True |" in result["stdout"]
    )
    assert "| row_count            |          2 |" in result["stdout"]


def test_cli_simple_run_console_plugin_metric(valid_config_file_plugin):
    result = run_cli_via_subprocess(
        ["-c", valid_config_file_plugin.name], cwd=valid_config_file_plugin.parent
    )
    print("--- test_cli_simple_run_console_plugin_metric ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "est_plugin" in result["stdout"]
    assert "column_mean" in result["stdout"]  # Check for the real metric used
    assert "| column_mean        |       15.0 |" in result["stdout"]


def test_cli_simple_run_metric_failure(config_file_fail_metric):
    result = run_cli_via_subprocess(
        ["-c", config_file_fail_metric.name], cwd=config_file_fail_metric.parent
    )
    print("--- test_cli_simple_run_metric_failure ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0  # CLI should still exit 0 even with metric errors
    assert "est_fail" in result["stdout"]
    assert "this_metric_should_not_exist_ever" in result["stdout"]
    # Check for the error message indicating the metric wasn't found
    assert (
        "ERROR: Unexpected evaluator error - ConfigError" in result["stdout"]
        or "Metric 'this_metric_should_not_exist_ever' not found" in result["stdout"]
    )


def test_cli_simple_run_outfile(valid_config_file_core):
    out_file = valid_config_file_core.parent / "results_cli.csv"
    if out_file.exists():
        out_file.unlink()

    result = run_cli_via_subprocess(
        ["-c", valid_config_file_core.name, "--out", out_file.name],
        cwd=valid_config_file_core.parent,
    )
    print("--- test_cli_simple_run_outfile ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert out_file.exists()
    content = out_file.read_text()
    print(f"OUTFILE CONTENT:\n{content}")
    assert "metric,value,estimator" in content  # Check header
    assert (
        "data_exists_in_slice,1,est_core" in content
        or "data_exists_in_slice,True,est_core" in content
    )
    assert "row_count,2,est_core" in content


def test_cli_config_not_found(test_files_dir):
    result = run_cli_via_subprocess(["-c", "nonexistent.yaml"], cwd=test_files_dir)
    assert result["exit_code"] != 0
    assert "Config file not found" in result["stderr"]


def test_cli_missing_config_arg():
    result = run_cli_via_subprocess([])
    assert result["exit_code"] != 0
    assert "usage: cli.py" in result["stderr"] or "usage: quivra" in result["stderr"]
    # Corrected assertion based on typical argparse error message from subprocess context
    assert (
        "the following arguments are required: -c/--config" in result["stderr"]
        or "error: the following arguments are required: -c/--config"
        in result["stderr"]
    )


def test_cli_log_level(valid_config_file_core):
    # caplog cannot capture logs from subprocess easily.
    # We test that the command runs successfully, implying log level was accepted.
    # Checking the actual log output would require capturing stderr from subprocess.
    result = run_cli_via_subprocess(
        ["-c", valid_config_file_core.name, "--log-level", "DEBUG"],
        cwd=valid_config_file_core.parent,
    )
    print("--- test_cli_log_level ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    # Check stderr for DEBUG messages (since default handler logs to stderr)
    assert "DEBUG    [quivra" in result["stderr"]
