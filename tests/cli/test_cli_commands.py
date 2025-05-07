# tests/cli/test_cli_commands.py
import os
import shutil  # Keep if needed for other tests, not used here directly
import subprocess
import sys
from pathlib import Path

import pytest
import yaml


# Helper to run Quivra CLI
def run_quivra_cli(args_list: list, cwd=None) -> subprocess.CompletedProcess:
    """Runs the Quivra CLI using 'python -m quivra.cli'."""
    # FIXED: Invoke the specific cli module instead of the package
    command = [sys.executable, "-m", "quivra.cli"] + args_list
    print(f"\nRunning CLI: {' '.join(command)}")
    # Set PYTHONPATH to include the 'src' directory if using src layout and running from root
    env = os.environ.copy()
    project_root = Path(
        __file__
    ).parent.parent.parent  # Adjust based on test file location relative to root
    src_dir = project_root / "src"  # Assuming src layout
    env["PYTHONPATH"] = f"{src_dir}{os.pathsep}{env.get('PYTHONPATH', '')}"

    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,  # Don't check return code here, assert it in tests
        cwd=cwd or project_root,  # Run from project root by default
        env=env,
    )


# Fixture to provide a basic valid config file path
@pytest.fixture
def valid_config_file(tmp_path: Path, sample_csv_path: Path) -> Path:
    # Ensure the path in the config is absolute or relative to the CWD used in run_quivra_cli
    abs_csv_path = sample_csv_path.resolve()
    cfg = {
        "datasets": [
            {"name": "ds1", "files": [{"alias": "f1", "path": str(abs_csv_path)}]}
        ],
        "estimators": [
            {
                "name": "e1",
                "dataset": "ds1",
                "view": "vertical-multi",
                "default_metrics": ["data_exists_in_slice"],
            }
        ],
    }
    cfg_path = tmp_path / "valid_config.yaml"
    with open(cfg_path, "w") as f:
        yaml.dump(cfg, f)

    # Create dummy metrics package relative to the test CWD if needed by run_quivra_cli
    metrics_dir = (
        tmp_path / "src" / "metrics"
    )  # Assuming src layout relative to tmp_path CWD
    metrics_dir.mkdir(parents=True, exist_ok=True)
    (metrics_dir / "__init__.py").touch()
    dummy_metric_content = """
import polars as pl
# Correct import path assuming src layout
from quivra.registry import register
@register
class DataExistsInSlice:
    name = "data_exists_in_slice"
    __doc__ = "Test doc"
    def __call__(self, df: pl.LazyFrame) -> int: # Use __call__
        if not df.columns: return 0
        return 0 if df.limit(1).collect().is_empty() else 1
"""
    (metrics_dir / "dummy_metric.py").write_text(dummy_metric_content)
    # Also need dummy quivra package structure if running from tmp_path
    quivra_dir = tmp_path / "src" / "quivra"
    quivra_dir.mkdir(parents=True, exist_ok=True)
    (quivra_dir / "__init__.py").touch()

    return cfg_path


# --- CLI Tests ---


def test_cli_version(tmp_path):
    # No need for dummy packages here as we just check version
    result = run_quivra_cli(["--version"])
    assert result.returncode == 0
    # Adjust version string if needed
    assert "quivra 1.3.0" in result.stdout  # Version from pyproject.toml


def test_cli_list_metrics(tmp_path):
    # Create dummy metrics package in the expected location relative to CWD
    metrics_dir = tmp_path / "src" / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    (metrics_dir / "__init__.py").touch()
    (metrics_dir / "dummy_metric.py").write_text("""
from quivra.registry import register
@register
class MyTestMetric:
    '''My test description.'''
    name = "my_test_metric"
    def __call__(self, df): return 0
""")
    # Need dummy quivra package for cli import
    quivra_dir = tmp_path / "src" / "quivra"
    quivra_dir.mkdir(parents=True, exist_ok=True)
    (quivra_dir / "__init__.py").touch()
    (quivra_dir / "cli.py").touch()  # Need cli.py to exist for -m quivra.cli

    result = run_quivra_cli(["--list-metrics"], cwd=tmp_path)
    assert result.returncode == 0
    assert "Available Metrics" in result.stdout
    assert "my_test_metric" in result.stdout
    assert "My test description." in result.stdout


def test_cli_validate_only(valid_config_file: Path):
    # Run from the directory containing the config file and the dummy src structure
    result = run_quivra_cli(
        ["-c", str(valid_config_file.name), "--validate-only"],
        cwd=valid_config_file.parent,
    )
    assert result.returncode == 0
    assert "Validation successful." in result.stderr  # Check log output


def test_cli_simple_run_console(valid_config_file: Path):
    result = run_quivra_cli(
        ["-c", str(valid_config_file.name)], cwd=valid_config_file.parent
    )
    assert result.returncode == 0
    assert "estimator" in result.stdout  # Check for table header
    assert "e1" in result.stdout
    assert "data_exists_in_slice" in result.stdout


def test_cli_simple_run_outfile(valid_config_file: Path):
    out_file = valid_config_file.parent / "results.csv"
    result = run_quivra_cli(
        ["-c", str(valid_config_file.name), "--out", str(out_file.name)],
        cwd=valid_config_file.parent,
    )
    assert result.returncode == 0
    assert out_file.exists()
    content = out_file.read_text()
    assert "estimator,metric,value" in content  # Check header (approx)
    # Check specific content based on dummy metric
    assert "e1,data_exists_in_slice,1" in content


def test_cli_multi_config(
    tmp_path, sample_csv_path, sample_json_path, config_file_factory
):
    # Resolve paths relative to tmp_path for config files
    abs_csv_path = sample_csv_path.resolve()
    abs_json_path = sample_json_path.resolve()

    cfg1_path = config_file_factory(
        "cfg1.yaml",
        f"""
datasets:
  - name: ds1
    files: [{{alias: f1, path: "{str(abs_csv_path)}"}}]
estimators:
  - name: est1
    dataset: ds1
    view: vertical-multi
    default_metrics: [data_exists_in_slice]
""",
    )
    cfg2_path = config_file_factory(
        "cfg2.yaml",
        f"""
datasets:
  - name: ds2 # New dataset
    files: [{{alias: f2, path: "{str(abs_json_path)}"}}]
estimators:
  - name: est2 # New estimator
    dataset: ds2
    view: vertical-multi
    default_metrics: [data_exists_in_slice]
""",
    )
    # Create dummy metrics package and quivra structure in tmp_path
    metrics_dir = tmp_path / "src" / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    (metrics_dir / "__init__.py").touch()
    (metrics_dir / "dummy_metric.py").write_text("""
import polars as pl
from quivra.registry import register
@register
class DataExistsInSlice:
    name="data_exists_in_slice"; __doc__="Test doc"; def __call__(self,df): return 1
""")
    quivra_dir = tmp_path / "src" / "quivra"
    quivra_dir.mkdir(parents=True, exist_ok=True)
    (quivra_dir / "__init__.py").touch()
    (quivra_dir / "cli.py").touch()  # Need cli.py to exist for -m quivra.cli

    result = run_quivra_cli(
        ["-c", str(cfg1_path.name), "-c", str(cfg2_path.name)], cwd=tmp_path
    )
    assert result.returncode == 0
    assert "est1" in result.stdout
    assert "est2" in result.stdout  # Check both ran


def test_cli_config_not_found(tmp_path):
    # Create dummy src structure so cli can be found
    quivra_dir = tmp_path / "src" / "quivra"
    quivra_dir.mkdir(parents=True, exist_ok=True)
    (quivra_dir / "__init__.py").touch()
    (quivra_dir / "cli.py").touch()

    result = run_quivra_cli(["-c", "nonexistent.yaml"], cwd=tmp_path)
    assert result.returncode != 0
    # FIXED: Check for the actual error message from Quivra
    assert "Config file not found" in result.stderr


def test_cli_missing_config_arg(tmp_path):
    # Create dummy src structure
    quivra_dir = tmp_path / "src" / "quivra"
    quivra_dir.mkdir(parents=True, exist_ok=True)
    (quivra_dir / "__init__.py").touch()
    (quivra_dir / "cli.py").touch()
    # Need metrics package for metric loading step
    metrics_dir = tmp_path / "src" / "metrics"
    metrics_dir.mkdir(parents=True, exist_ok=True)
    (metrics_dir / "__init__.py").touch()

    result = run_quivra_cli([], cwd=tmp_path)  # No -c or --list-metrics
    assert result.returncode != 0
    # FIXED: Check for the actual argparse error message
    assert "the following arguments are required: -c/--config" in result.stderr


def test_cli_log_level(valid_config_file: Path):
    # Run from the directory containing the config file and the dummy src structure
    result = run_quivra_cli(
        ["-c", str(valid_config_file.name), "--log-level", "DEBUG"],
        cwd=valid_config_file.parent,
    )
    assert result.returncode == 0
    assert "[DEBUG   ]" in result.stderr  # Check for debug level log messages in stderr
