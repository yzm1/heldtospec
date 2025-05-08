# tests/cli/test_cli_commands.py
import logging
import os
import runpy  # Use runpy for better CLI execution simulation
import sys
from io import StringIO
from pathlib import Path
from unittest import mock

import polars as pl
import pytest

# Import necessary components directly
from quivra import registry
from quivra.log import logger


# --- Fixtures ---
@pytest.fixture(autouse=True)
def manage_registry_and_metrics_cli(monkeypatch):
    """
    Fixture specifically for CLI tests.
    1. Clears the registry.
    2. Directly registers dummy metrics needed ONLY for CLI tests.
    3. Patches the discovery function to PREVENT it from running during CLI execution,
       ensuring only the fixture's metrics are seen by the CLI run.
    """
    # Ensure a clean slate for the registry used by this test session
    registry._REGISTRY.clear()
    print(f"[Fixture Setup] Registry cleared. ID: {id(registry._REGISTRY)}")

    # --- Direct Registration for CLI tests ---
    # These metrics will be available when cli.main -> run_pipeline -> evaluator -> registry.metric is called
    @registry.register
    class CoreDataExists:
        name = "core_data_exists"
        __doc__ = "Core test metric: data exists."

        def __call__(self, df: pl.LazyFrame) -> int:
            try:
                return 0 if df.limit(1).collect().is_empty() else 1
            except Exception:
                return 0

    @registry.register
    class RowCount:
        name = "row_count"
        __doc__ = "Core test metric: row count."

        def __call__(self, df: pl.LazyFrame) -> int:
            try:
                return df.collect().height
            except Exception:
                return 0

    @registry.register
    class FailMetric:
        name = "fail_metric"
        __doc__ = "Core test metric: always fails."

        def __call__(self, df: pl.LazyFrame):
            raise ValueError("Metric failed intentionally")

    @registry.register
    class CliPluginMetric:
        name = "cli_plugin_metric_loaded"
        __doc__ = "Metric from CLI test plugin."

        def __call__(self, df: pl.LazyFrame) -> str:
            return "cli_plugin_works"

    # --- Verify registry population within the fixture ---
    registered_in_fixture = list(registry.get_all_metrics().keys())
    print(
        f"[Fixture Setup] Metrics registered: {registered_in_fixture}. ID: {id(registry._REGISTRY)}"
    )
    assert "core_data_exists" in registered_in_fixture
    assert "row_count" in registered_in_fixture
    assert "fail_metric" in registered_in_fixture
    assert "cli_plugin_metric_loaded" in registered_in_fixture

    # --- Patch discovery within the CLI module's context ---
    # This prevents cli.main from running the actual discovery, which might clear
    # or fail to find metrics depending on the test environment's state/paths.
    # The CLI run will now rely *only* on the metrics registered above.
    mock_discovery = mock.MagicMock()
    monkeypatch.setattr("quivra.cli.discover_and_load_all_metrics", mock_discovery)
    print("[Fixture Setup] Patched quivra.cli.discover_and_load_all_metrics")

    yield  # Test runs here

    # --- Cleanup ---
    registry._REGISTRY.clear()
    print(f"[Fixture Teardown] Registry cleared. ID: {id(registry._REGISTRY)}")


# --- Test Execution Helper ---
def run_cli_in_process(args_list: list[str], cwd: Path | None = None):
    """
    Runs the Quivra CLI's main function within the current process using runpy.
    Captures stdout, stderr, and SystemExit exceptions.
    """
    original_argv = sys.argv
    original_cwd = Path.cwd()
    module_path = "quivra.cli"
    sys.argv = [module_path] + args_list  # runpy expects script path as argv[0]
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
        # Execute the module's main block (__name__ == "__main__")
        runpy.run_module(module_path, run_name="__main__")
        # If runpy completes without SystemExit, assume exit code 0
        exit_code = 0
    except SystemExit as e:
        exit_code = e.code if isinstance(e.code, int) else (1 if e.code is None else 0)
        print(f"[run_cli_in_process] Caught SystemExit with code: {exit_code}")
    except Exception as e:
        exception_raised = e
        exit_code = 1  # Indicate failure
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
    cfg_content = f"""
datasets:
  - name: ds_core
    files: [{{alias: f_core, path: "{sample_csv_path_for_cli.name}"}}]
estimators:
  - name: est_core
    dataset: ds_core
    view: vertical-multi
    default_metrics: [core_data_exists, row_count]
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
    default_metrics: [cli_plugin_metric_loaded]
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
    default_metrics: [fail_metric]
"""
    cfg_path = test_files_dir / "config_fail.yaml"
    cfg_path.write_text(cfg_content)
    return cfg_path


# --- Test Cases ---


def test_cli_version():
    result = run_cli_in_process(["--version"])
    assert result["exit_code"] == 0
    assert "quivra 0.4.0" in result["stdout"]


# This test relies on the fixture `manage_registry_and_metrics_cli`
def test_cli_list_metrics(manage_registry_and_metrics_cli):
    result = run_cli_in_process(["--list-metrics"])
    print("--- test_cli_list_metrics ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "Available Metrics" in result["stdout"]
    # Check for metrics registered by the fixture
    assert "core_data_exists" in result["stdout"]
    assert "row_count" in result["stdout"]
    assert "fail_metric" in result["stdout"]
    assert "cli_plugin_metric_loaded" in result["stdout"]


# This test relies on the fixture `manage_registry_and_metrics_cli`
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
    assert "Validation successful." in caplog.text  # Check log message


# This test relies on the fixture `manage_registry_and_metrics_cli`
def test_cli_simple_run_console_core_metric(valid_config_file_core):
    result = run_cli_in_process(
        ["-c", valid_config_file_core.name], cwd=valid_config_file_core.parent
    )
    print("--- test_cli_simple_run_console_core_metric ---")
    print("STDOUT:", result["stdout"])
    print("STDERR:", result["stderr"])
    print("EXIT CODE:", result["exit_code"])
    print("--------------------------")
    assert result["exit_code"] == 0
    assert "est_core" in result["stdout"]  # Check estimator name in output
    assert "core_data_exists" in result["stdout"]  # Check metric name in output
    assert "row_count" in result["stdout"]  # Check metric name in output
    # Check for specific values in the output table (adjust format if needed)
    assert (
        "| core_data_exists   |          1 |" in result["stdout"]
        or "| core_data_exists   |       True |" in result["stdout"]
    )
    assert "| row_count          |          2 |" in result["stdout"]


# This test relies on the fixture `manage_registry_and_metrics_cli`
def test_cli_simple_run_console_plugin_metric(valid_config_file_plugin):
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
    assert "cli_plugin_metric_loaded" in result["stdout"]
    assert "cli_plugin_works" in result["stdout"]  # Check the metric's return value


# This test relies on the fixture `manage_registry_and_metrics_cli`
def test_cli_simple_run_metric_failure(config_file_fail_metric):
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
    assert "fail_metric" in result["stdout"]
    # Check for the specific error message format
    assert (
        "ERROR: Metric 'fail_metric' failed: Metric failed intentionally"
        in result["stdout"]
    )


# This test relies on the fixture `manage_registry_and_metrics_cli`
def test_cli_simple_run_outfile(valid_config_file_core):
    out_file = valid_config_file_core.parent / "results_cli.csv"
    if out_file.exists():
        out_file.unlink()  # Ensure clean state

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
    # Check data rows (allow for boolean or integer representation of data_exists)
    assert (
        "core_data_exists,1,est_core" in content
        or "core_data_exists,True,est_core" in content
    )
    assert "row_count,2,est_core" in content


def test_cli_config_not_found(test_files_dir):
    result = run_cli_in_process(["-c", "nonexistent.yaml"], cwd=test_files_dir)
    assert result["exit_code"] != 0
    assert (
        "Config file not found" in result["stderr"]
    )  # Error message from load_configs_from_paths


def test_cli_missing_config_arg():
    result = run_cli_in_process([])
    assert result["exit_code"] != 0
    assert "usage:" in result["stderr"]  # Basic argparse help/error output
    # More specific check for argparse error
    assert "the following arguments are required: -c/--config" in result["stderr"]


# This test relies on the fixture `manage_registry_and_metrics_cli`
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
    # Check the captured log text for the level change message
    assert "Log level set to DEBUG via CLI argument." in caplog.text
    # Check if actual DEBUG messages were logged (e.g., from evaluator)
    assert "DEBUG    [quivra" in caplog.text
