import subprocess
import sys
from pathlib import Path
import pytest
import yaml
import shutil

# Helper to run Quivra CLI
def run_quivra_cli(args_list: list, cwd=None) -> subprocess.CompletedProcess:
    # Ensure the quivra module can be found
    # Best way is often to install the package in editable mode (`pip install -e .`)
    # before running tests, or manage PYTHONPATH.
    command = [sys.executable, "-m", "quivra"] + args_list
    print(f"\nRunning CLI: {' '.join(command)}") # Print command for debugging
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=cwd)

# Fixture to provide a basic valid config file path
@pytest.fixture
def valid_config_file(tmp_path: Path, sample_csv_path: Path) -> Path:
    cfg = {
        "datasets": [{"name": "ds1", "files": [{"alias": "f1", "path": str(sample_csv_path)}]}],
        "estimators": [{"name": "e1", "dataset": "ds1", "view": "vertical-multi", "default_metrics": ["data_exists_in_slice"]}]
    }
    cfg_path = tmp_path / "valid_config.yaml"
    with open(cfg_path, 'w') as f: yaml.dump(cfg, f)
    # Need metrics package available for this test to find data_exists_in_slice
    # Create dummy metrics package if needed for isolated testing
    metrics_dir = tmp_path / "metrics"
    metrics_dir.mkdir(exist_ok=True)
    (metrics_dir / "__init__.py").touch()
    # Create a dummy metric file if 'data_exists_in_slice' isn't built-in/available
    dummy_metric_content = """
import polars as pl
from quivra.registry import register
@register
class DataExistsInSlice:
name = "data_exists_in_slice"
def call(self, df: pl.LazyFrame) -> int: return 1 # Dummy implementation
"""
    (metrics_dir / "dummy_metric.py").write_text(dummy_metric_content)
    return cfg_path

def test_cli_version(tmp_path):
    # Create dummy metrics package in tmp_path CWD
    (tmp_path / "metrics").mkdir(exist_ok=True)
    (tmp_path / "metrics" / "__init__.py").touch()
    result = run_quivra_cli(["--version"], cwd=tmp_path)
    assert result.returncode == 0
    assert "quivra 1.3.0-final" in result.stdout # Check version from cli.py

def test_cli_list_metrics(tmp_path):
    # Create dummy metrics package needed for loading
    metrics_dir = tmp_path / "metrics"
    metrics_dir.mkdir(exist_ok=True)
    (metrics_dir / "__init__.py").touch()
    (metrics_dir / "dummy_metric.py").write_text("""
from quivra.registry import register
@register
class MyTestMetric:
'''My test description.'''
name = "my_test_metric"
def call(self, df): return 0
""")
    result = run_quivra_cli(["--list-metrics"], cwd=tmp_path)
    assert result.returncode == 0
    assert "Available Metrics" in result.stdout
    assert "my_test_metric" in result.stdout
    assert "My test description." in result.stdout

def test_cli_validate_only(valid_config_file: Path):
    result = run_quivra_cli(["-c", str(valid_config_file), "--validate-only"], cwd=valid_config_file.parent)
    assert result.returncode == 0
    # Check log output for validation success message
    assert "No execution (--validate-only)" in result.stderr # Check logs (stderr by default)

def test_cli_simple_run_console(valid_config_file: Path):
    result = run_quivra_cli(["-c", str(valid_config_file)], cwd=valid_config_file.parent)
    assert result.returncode == 0
    assert "estimator" in result.stdout # Check for table header
    assert "e1" in result.stdout
    assert "data_exists_in_slice" in result.stdout

def test_cli_simple_run_outfile(valid_config_file: Path, tmp_path):
    out_file = tmp_path / "results.csv"
    result = run_quivra_cli(["-c", str(valid_config_file), "--out", str(out_file)], cwd=valid_config_file.parent)
    assert result.returncode == 0
    assert out_file.exists()
    content = out_file.read_text()
    assert "estimator,metric,value" in content # Check header (approx)
    assert "e1,data_exists_in_slice,1" in content

def test_cli_multi_config(tmp_path, sample_csv_path, sample_json_path, config_file_factory):
    cfg1_path = config_file_factory("cfg1.yaml", f"""
datasets:
    name: ds1
    files: [{{alias: f1, path: "{str(sample_csv_path)}"}}]

estimators:
    name: est1
    dataset: ds1
    view: vertical-multi
    default_metrics: [data_exists_in_slice]
""")
    cfg2_path = config_file_factory("cfg2.yaml", f"""
datasets:
    name: ds2 # New dataset
    files: [{{alias: f2, path: "{str(sample_json_path)}"}}]

estimators:
    name: est2 # New estimator
    dataset: ds2
    view: vertical-multi
    default_metrics: [data_exists_in_slice]
""")
    # Create dummy metrics package
    metrics_dir = tmp_path / "metrics"
    metrics_dir.mkdir(exist_ok=True)
    (metrics_dir / "init.py").touch()
    (metrics_dir / "dummy_metric.py").write_text("""
    import polars as pl; from quivra.registry import register
    @register
    class DataExistsInSlice:
    name="data_exists_in_slice"; __doc__="Test doc"; def call(self,df): return 1
    """)

    result = run_quivra_cli(["-c", str(cfg1_path), "-c", str(cfg2_path)], cwd=tmp_path)
    assert result.returncode == 0
    assert "est1" in result.stdout
    assert "est2" in result.stdout # Check both ran

def test_cli_config_not_found(tmp_path):
    result = run_quivra_cli(["-c", str(tmp_path / "nonexistent.yaml")], cwd=tmp_path)
    assert result.returncode != 0
    assert "Config file not found" in result.stderr # Check error log

def test_cli_missing_config_arg(tmp_path):
    # Create dummy metrics package so --list-metrics isn't required
    (tmp_path / "metrics").mkdir(exist_ok=True)
    (tmp_path / "metrics" / "init.py").touch()
    result = run_quivra_cli([], cwd=tmp_path) # No -c or --list-metrics
    assert result.returncode != 0
    assert "required: -c/--config" in result.stderr # Check argparse error

def test_cli_log_level(valid_config_file: Path):
    result = run_quivra_cli(["-c", str(valid_config_file), "--log-level", "DEBUG"], cwd=valid_config_file.parent)
    assert result.returncode == 0
    assert "[DEBUG   ]" in result.stderr # Check for debug level log messages