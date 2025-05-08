# tests/cli/test_cli_commands.py
import logging
import os
import runpy
import sys
from io import StringIO
from pathlib import Path
from unittest import mock  # Keep mock for potential future use, but not for discovery

import polars as pl
import pytest

# Import necessary components directly
from quivra import registry  # Import registry to clear it
from quivra.log import logger


# --- Fixtures ---
@pytest.fixture(autouse=True)  # Apply to all tests in this module
def ensure_clean_registry_for_cli_tests():
    """
    Ensures the global registry is clear before each CLI test.
    Relies on the actual discovery mechanism running within runpy.
    """
    registry._REGISTRY.clear()
    print("[Fixture Setup] Cleared global registry before CLI test.")
    yield
    registry._REGISTRY.clear()
    print("[Fixture Teardown] Cleared global registry after CLI test.")


# --- Test Execution Helper (Unchanged) ---
def run_cli_in_process(args_list: list[str], cwd: Path | None = None):
    """Runs the Quivra CLI's main function using runpy."""
    original_argv = sys.argv
    original_cwd = Path.cwd()
    module_path = "quivra.cli"
    # Ensure the first argument is the module path for runpy
    sys.argv = [module_path] + args_list
    print(
        f"[run_cli_in_process] Running with args: {sys.argv}, CWD: {cwd or original_cwd}"
    )

    if cwd:
        if not cwd.is_dir():
            raise FileNotFoundError(f"Test CWD does not exist: {cwd}")
        os.chdir(cwd)

    stdout_capture = StringIO()
    stderr_capture = StringIO()
    original_stdout, original_stderr = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = stdout_capture, stderr_capture

    exit_code = 0
    exception_raised = None

    try:
        # runpy executes the module's __main__ block if present, or just the module
        runpy.run_module(module_path, run_name="__main__")
        # If runpy completes without SystemExit, assume exit code 0
        exit_code = 0
    except SystemExit as e:
        exit_code = e.code if isinstance(e.code, int) else (1 if e.code is None else 0)
        print(f"[run_cli_in_process] Caught SystemExit with code: {exit_code}")
    except Exception as e:
        exception_raised = e
        exit_code = 1
        import traceback

        print(f"[run_cli_in_process] Caught Exception: {e}")
        traceback.print_exc(file=stderr_capture)
    finally:
        sys.argv = original_argv
        if cwd and original_cwd.exists():
            os.chdir(original_cwd)
        sys.stdout, sys.stderr = original_stdout, original_stderr
        print(f"[run_cli_in_process] Finished. Exit code: {exit_code}")

    return {
        "stdout": stdout_capture.getvalue(),
        "stderr": stderr_capture.getvalue(),
        "exit_code": exit_code,
        "exception": exception_raised,
    }


# --- Test File/Config Fixtures (Unchanged) ---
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
    # Use REAL metric names now, assuming discovery works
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
    # This test might become tricky if plugins aren't installed in the test env
    # For now, assume a metric that SHOULD exist from built-ins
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
    # Need a metric that reliably fails or doesn't exist
    cfg_content = f"""
datasets:
  - name: ds_fail
    files: [{{alias: f_fail, path: "{sample_csv_path_for_cli.name}"}}]
estimators:
  - name: est_fail
    dataset: ds_fail
    view: vertical-multi
    default_metrics: [this_metric_should_not_exist_ever] # Use a non-existent metric
"""
    cfg_path = test_files_dir / "config_fail.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


# --- Test Cases ---


def test_cli_version():
    result = run_cli_in_process(["--version"])
    assert result["exit_code"] == 0
    assert "quivra 0.4.0" in result["stdout"]


def test_cli_list_metrics():
    # This test now relies on the REAL discovery running correctly via runpy
    result = run_cli_in_process(["--list-metrics"])
    print("--- test_cli_list_metrics ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    # Check that the output contains the metrics found in the manual run
    assert "Available Metrics" in result["stdout"]
    assert "data_exists_in_slice" in result["stdout"]
    assert "row_count" in result["stdout"]
    assert "column_mean" in result["stdout"]
    # Add more checks based on the user's successful manual output if needed
    assert "AdoptionCategoryCheck" in result["stdout"]


def test_cli_validate_only(valid_config_file_core, caplog):
    with caplog.at_level(logging.INFO, logger="quivra"):
        result = run_cli_in_process(
            ["-c", valid_config_file_core.name, "--validate-only"],
            cwd=valid_config_file_core.parent,
        )
    print("--- test_cli_validate_only ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("LOGS:", caplog.text)
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "Validation successful." in caplog.text


def test_cli_simple_run_console_core_metric(valid_config_file_core):
    # Relies on REAL discovery finding the REAL metrics
    result = run_cli_in_process(
        ["-c", valid_config_file_core.name], cwd=valid_config_file_core.parent
    )
    print("--- test_cli_simple_run_console_core_metric ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "est_core" in result["stdout"]
    assert "data_exists_in_slice" in result["stdout"]  # Real metric name
    assert "row_count" in result["stdout"]  # Real metric name
    # Check the output table format (adjust if tabulate format changes)
    assert (
        "| data_exists_in_slice |          1 |" in result["stdout"]
        or "| data_exists_in_slice |       True |" in result["stdout"]
    )
    assert "| row_count            |          2 |" in result["stdout"]


def test_cli_simple_run_console_plugin_metric(valid_config_file_plugin):
    # This test now uses a real built-in metric 'column_mean'
    result = run_cli_in_process(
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
    # Check the output for column_mean (avg of 10, 20 is 15)
    assert "| column_mean        |       15.0 |" in result["stdout"]


def test_cli_simple_run_metric_failure(config_file_fail_metric):
    # This test now uses a non-existent metric name
    result = run_cli_in_process(
        ["-c", config_file_fail_metric.name], cwd=config_file_fail_metric.parent
    )
    print("--- test_cli_simple_run_metric_failure ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0  # CLI should still exit 0
    assert "est_fail" in result["stdout"]
    assert "this_metric_should_not_exist_ever" in result["stdout"]
    # Check for the specific error message format for a metric not found
    assert (
        "ERROR: Unexpected evaluator error - ConfigError" in result["stdout"]
        or "Metric 'this_metric_should_not_exist_ever' not found" in result["stdout"]
    )  # Allow for variation


def test_cli_simple_run_outfile(valid_config_file_core):
    out_file = valid_config_file_core.parent / "results_cli.csv"
    if out_file.exists():
        out_file.unlink()

    result = run_cli_in_process(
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
    # Check for real metric results
    assert (
        "data_exists_in_slice,1,est_core" in content
        or "data_exists_in_slice,True,est_core" in content
    )
    assert "row_count,2,est_core" in content


def test_cli_config_not_found(test_files_dir):
    result = run_cli_in_process(["-c", "nonexistent.yaml"], cwd=test_files_dir)
    assert result["exit_code"] != 0
    assert "Config file not found" in result["stderr"]


def test_cli_missing_config_arg():
    result = run_cli_in_process([])
    assert result["exit_code"] != 0
    assert "usage: cli.py" in result["stderr"] or "usage: quivra" in result["stderr"]
    # Check argparse error message
    assert "the following arguments are required: -c/--config" in result["stderr"]


def test_cli_log_level(valid_config_file_core, caplog):
    with caplog.at_level(logging.DEBUG, logger="quivra"):
        result = run_cli_in_process(
            ["-c", valid_config_file_core.name, "--log-level", "DEBUG"],
            cwd=valid_config_file_core.parent,
        )
    print("--- test_cli_log_level ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("LOGS:", caplog.text)
    print("--------------------------")
    assert result["exit_code"] == 0
    # Check the log message from log.py confirming the level change
    assert "Log level for 'quivra' set to DEBUG" in caplog.text
    # Check that actual DEBUG messages were produced by the run
    assert "DEBUG    [quivra" in caplog.text
