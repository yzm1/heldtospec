# tests/cli/test_cli_commands.py
import logging
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import polars as pl
import pytest

from quivra import registry
from quivra.log import logger as quivra_logger


@pytest.fixture(autouse=True)
def ensure_clean_registry_for_cli_tests():
    # Clear registry before each test in this module
    # and restore after if necessary (though usually not for CLI tests)
    original_metrics = registry._REGISTRY.copy()
    registry._REGISTRY.clear()
    # Also ensure built-in metrics are loaded for each CLI test run context
    # This simulates the discovery that happens in main()
    from quivra.metric_loader import discover_and_load_all_metrics

    discover_and_load_all_metrics()
    yield
    registry._REGISTRY.clear()
    registry._REGISTRY.update(original_metrics)


def run_cli_via_subprocess(args_list: list[str], cwd: Path | None = None) -> dict:
    python_executable = sys.executable
    # Assuming the tests are run from the project root or PYTHONPATH is set up
    # to find quivra.cli
    command = [python_executable, "-m", "quivra.cli"] + args_list

    # Capture environment to ensure PYTHONPATH is correctly set for the subprocess
    env = os.environ.copy()
    project_root = Path(__file__).resolve().parent.parent.parent
    src_path = project_root / "src"

    # Construct PYTHONPATH: add src, project_root, and existing PYTHONPATH
    # Ensure paths are strings and filter out potential empty strings from os.environ.get
    pythonpath_parts = [str(src_path), str(project_root)]
    existing_pythonpath = env.get("PYTHONPATH", "")
    if existing_pythonpath:
        pythonpath_parts.append(existing_pythonpath)

    env["PYTHONPATH"] = os.pathsep.join(pythonpath_parts)
    env["PYTHONIOENCODING"] = "utf-8"  # Ensure consistent encoding
    env["PYTHONUTF8"] = "1"

    process = subprocess.run(
        command,
        capture_output=True,
        text=True,  # Decodes stdout/stderr as text
        cwd=cwd,
        check=False,  # Don't raise exception on non-zero exit
        env=env,
        encoding="utf-8",  # Specify encoding for Popen
    )
    return {
        "stdout": process.stdout,
        "stderr": process.stderr,
        "exit_code": process.returncode,
    }


@pytest.fixture
def cli_test_files_dir(tmp_path: Path) -> Path:
    files_dir = tmp_path / "cli_run_files_v2"
    files_dir.mkdir(exist_ok=True)
    return files_dir


@pytest.fixture
def sample_csv_for_cli(cli_test_files_dir: Path) -> Path:
    path = cli_test_files_dir / "sample_cli_data_v2.csv"
    df = pl.DataFrame(
        {"id": [1, 2, 3], "value_a": [10.0, 20.0, 30.0], "value_b": [1.1, 2.2, 3.3]}
    )
    df.write_csv(path)
    return path


@pytest.fixture
def valid_config_yaml_v0_6_0(
    cli_test_files_dir: Path, sample_csv_for_cli: Path
) -> Path:
    # Use .resolve() and .as_posix() for cross-platform path compatibility in YAML
    data_file_path_str = sample_csv_for_cli.resolve().as_posix()
    cfg_content = f"""
data_sources:
  - name: ds_cli_test
    files: [{{alias: f_cli, path: "{data_file_path_str}"}}]
analysis_tasks:
  - name: task_cli_basic
    dataset: ds_cli_test
    view: column_global
    default_metrics: [row_count, column_mean]
"""
    cfg_path = cli_test_files_dir / "config_cli_v0_6_0_v2.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


@pytest.fixture
def config_metric_fail_yaml_v0_6_0(
    cli_test_files_dir: Path, sample_csv_for_cli: Path
) -> Path:
    data_file_path_str = sample_csv_for_cli.resolve().as_posix()
    cfg_content = f"""
data_sources:
  - name: ds_cli_fail
    files: [{{alias: f_fail, path: "{data_file_path_str}"}}]
analysis_tasks:
  - name: task_metric_should_fail
    dataset: ds_cli_fail
    view: column_global
    default_metrics: [non_existent_metric_for_cli_test_v2]
"""
    cfg_path = cli_test_files_dir / "config_metric_fail_v0_6_0_v2.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


# --- Test Cases ---
def test_cli_version():
    result = run_cli_via_subprocess(["--version"])
    assert result["exit_code"] == 0
    assert "quivra 0.6.0" in result["stdout"]


def test_cli_list_metrics():
    result = run_cli_via_subprocess(["--list-metrics"])
    assert result["exit_code"] == 0
    assert "Available Metrics" in result["stdout"]
    # Check for a known built-in metric (assuming it's loaded)
    assert "row_count" in result["stdout"]  # From basic_stats
    assert "Required Capabilities" in result["stdout"]


def test_cli_validate_only(valid_config_yaml_v0_6_0: Path):
    result = run_cli_via_subprocess(
        [
            "-c",
            str(valid_config_yaml_v0_6_0.resolve()),
            "--validate-only",
        ],  # Use absolute path
        cwd=valid_config_yaml_v0_6_0.parent,  # CWD can remain relative for this
    )
    assert result["exit_code"] == 0
    assert "analysis tasks validated successfully" in result["stderr"].lower()


def test_cli_simple_run_console(valid_config_yaml_v0_6_0: Path):
    result = run_cli_via_subprocess(
        ["-c", str(valid_config_yaml_v0_6_0.resolve())],
        cwd=valid_config_yaml_v0_6_0.parent,
    )
    # print("STDOUT:", result["stdout"]) # For debugging
    # print("STDERR:", result["stderr"]) # For debugging
    assert result["exit_code"] == 0
    assert "task_cli_basic" in result["stdout"]
    assert "row_count" in result["stdout"]
    assert "column_mean" in result["stdout"]

    # Given the unusual table format, check for key values more loosely.
    # This assumes the values themselves will appear.
    # Example: first result is (id, row_count, 3.0)
    # Example: fourth result is (value_a, column_mean, 20.0)
    # The table structure in stdout was:
    # | id        | ...
    # | row_count | ...
    # | 3.0       | ...
    # We need to find these values present in the output.
    # A more robust check would parse the table if its format was guaranteed.
    # For now, simple substring checks for the data points.
    assert "id" in result["stdout"]  # Column name
    assert "3.0" in result["stdout"]  # Value for row_count on 'id'
    assert "value_a" in result["stdout"]  # Column name
    assert "20.0" in result["stdout"]  # Value for column_mean on 'value_a'
    assert "2.0" in result["stdout"]  # Value for column_mean on 'id'
    assert "2.199" in result["stdout"]  # Value for column_mean on 'value_b' (approx)


def test_cli_run_metric_failure(config_metric_fail_yaml_v0_6_0: Path):
    result = run_cli_via_subprocess(
        ["-c", str(config_metric_fail_yaml_v0_6_0.resolve())],
        cwd=config_metric_fail_yaml_v0_6_0.parent,
    )
    assert result["exit_code"] == 0
    assert "task_metric_should_fail" in result["stdout"]

    # The metric name itself should appear in the 'metric' column of the output table
    assert "non_existent_metric_for_cli_test_v2" in result["stdout"]

    # The "value" for this metric in the output table will be the error message
    # from _apply_metric_and_get_value.
    # This catches the ConfigError from registry.metric and formats it.
    # FIX: Updated expected error string
    expected_error_value_part = "ERROR: Unexpected evaluator error - ConfigError: Metric 'non_existent_metric_for_cli_test_v2' not found. Available metrics:"
    assert expected_error_value_part in result["stdout"]


def test_cli_run_outfile(valid_config_yaml_v0_6_0: Path):
    out_file_name = "results_cli_output_v2.csv"
    out_file_abs_path = valid_config_yaml_v0_6_0.parent / out_file_name
    if out_file_abs_path.exists():
        out_file_abs_path.unlink()

    result = run_cli_via_subprocess(
        ["-c", str(valid_config_yaml_v0_6_0.resolve()), "--out", out_file_name],
        cwd=valid_config_yaml_v0_6_0.parent,
    )
    assert result["exit_code"] == 0
    assert out_file_abs_path.exists(), (
        f"Output file {out_file_abs_path} was not created."
    )
    content = out_file_abs_path.read_text()

    header_line = content.splitlines()[0]
    assert "analysis_task" in header_line
    assert "column" in header_line
    assert "metric" in header_line
    assert "value" in header_line
    assert "view_strategy" in header_line
    assert "task_name" in header_line

    assert "task_cli_basic" in content
    assert "column_global" in content
    assert "id,row_count,3.0" in content


def test_cli_config_not_found(cli_test_files_dir: Path):
    result = run_cli_via_subprocess(
        ["-c", "nonexistent_config_v2.yaml"], cwd=cli_test_files_dir
    )
    assert result["exit_code"] != 0
    assert "Config file not found: nonexistent_config_v2.yaml" in result["stderr"]


def test_cli_missing_config_arg():
    result = run_cli_via_subprocess([])
    assert result["exit_code"] != 0
    assert (
        "quivra: error: -c/--config required for pipeline execution."
        in result["stderr"]
    )


def test_cli_log_level(valid_config_yaml_v0_6_0: Path):
    result = run_cli_via_subprocess(
        ["-c", str(valid_config_yaml_v0_6_0.resolve()), "--log-level", "DEBUG"],
        cwd=valid_config_yaml_v0_6_0.parent,
    )
    assert result["exit_code"] == 0

    stderr_lines = result["stderr"].splitlines()

    # Check that the log level was set (this is an INFO message from quivra.log)
    assert any("Log level for 'quivra' set to DEBUG" in line for line in stderr_lines)

    # Check for actual DEBUG messages from any quivra module, ignoring debugger warnings
    # The prefix "DEBUG   [quivra" (3 spaces after DEBUG) should match logs from
    # the root 'quivra' logger or submodules like 'quivra.metric_loader'.
    expected_debug_prefix = "DEBUG   [quivra"
    found_debug_log = False
    for line in stderr_lines:
        if line.startswith(expected_debug_prefix):
            found_debug_log = True
            break
    assert found_debug_log, (
        f"Expected DEBUG log line starting with '{expected_debug_prefix}' not found in stderr:\n{result['stderr']}"
    )
