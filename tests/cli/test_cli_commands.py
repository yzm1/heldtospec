# tests/cli/test_cli_commands.py
import logging
import os
import re  # Import re for flexible matching
import shlex
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from quivra import (
    registry,  # Import registry to clear it if needed (though subprocess isolation helps)
)
from quivra.log import logger


# --- Fixtures ---
@pytest.fixture(autouse=True)
def ensure_clean_registry_fixture():
    registry._REGISTRY.clear()
    yield
    registry._REGISTRY.clear()


# --- Test Execution Helper (Using subprocess) ---
def run_cli_via_subprocess(args_list: list[str], cwd: Path | None = None):
    """
    Runs the Quivra CLI as a subprocess using 'python -m quivra.cli'.
    Captures stdout, stderr, and return code.
    Ensures the project's src directory is in PYTHONPATH for the subprocess.
    """
    python_executable = sys.executable
    project_root = Path(__file__).parent.parent.parent
    src_path = project_root / "src"
    current_pythonpath = os.environ.get("PYTHONPATH", "")
    subprocess_pythonpath = f"{src_path}{os.pathsep}{current_pythonpath}"
    env = os.environ.copy()
    env["PYTHONPATH"] = subprocess_pythonpath

    command = [python_executable, "-m", "quivra.cli"] + args_list
    command_str = shlex.join(command)
    # print(f"[run_cli_via_subprocess] Running command: {command_str}, CWD: {cwd or Path.cwd()}")
    # print(f"[run_cli_via_subprocess] Subprocess PYTHONPATH: {subprocess_pythonpath}")

    process = subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=cwd,
        check=False,
        env=env,
    )

    # print(f"[run_cli_via_subprocess] Exit Code: {process.returncode}")
    # print(f"[run_cli_via_subprocess] STDOUT:\n{process.stdout}")
    # print(f"[run_cli_via_subprocess] STDERR:\n{process.stderr}")

    return {
        "stdout": process.stdout,
        "stderr": process.stderr,
        "exit_code": process.returncode,
        "exception": None,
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
    result = run_cli_via_subprocess(["--list-metrics"])
    print("--- test_cli_list_metrics ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "Available Metrics" in result["stdout"]
    assert "data_exists_in_slice" in result["stdout"]
    assert "row_count" in result["stdout"]
    assert "column_mean" in result["stdout"]
    assert "AdoptionCategoryCheck" in result["stdout"]


def test_cli_validate_only(valid_config_file_core):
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
    assert "Validation successful." in result["stderr"]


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
    # Simpler check focusing on metric name and value, ignoring exact table format
    assert "data_exists_in_slice" in result["stdout"] and " 1 " in result["stdout"]
    assert "row_count" in result["stdout"] and " 2 " in result["stdout"]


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
    assert "column_mean" in result["stdout"]
    # Simpler check focusing on metric name and value
    assert "column_mean" in result["stdout"] and " 15.0 " in result["stdout"]


def test_cli_simple_run_metric_failure(config_file_fail_metric):
    result = run_cli_via_subprocess(
        ["-c", config_file_fail_metric.name], cwd=config_file_fail_metric.parent
    )
    print("--- test_cli_simple_run_metric_failure ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "est_fail" in result["stdout"]
    assert "this_metric_should_not_exist_ever" in result["stdout"]
    assert "ERROR: Unexpected evaluator error - ConfigError" in result["stdout"]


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
    assert "metric,value,estimator" in content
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
    assert "usage: quivra" in result["stderr"]
    # Check exact argparse error message
    assert (
        "error: Argument -c/--config is required for pipeline execution."
        in result["stderr"]
    )


def test_cli_log_level(valid_config_file_core):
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
    assert "Log level for 'quivra' set to DEBUG" in result["stderr"]
    assert "DEBUG    [quivra" in result["stderr"]
