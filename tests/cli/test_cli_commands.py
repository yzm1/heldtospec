# tests/cli/test_cli_commands.py
import os
import shutil  # For copying files in fixtures
import subprocess
import sys
from pathlib import Path
from typing import Optional

import pytest
import yaml

from quivra.log import logger


# Helper to run Quivra CLI
def run_quivra_cli(
    args_list: list, cwd: Optional[Path] = None
) -> subprocess.CompletedProcess:
    """Runs the Quivra CLI using 'python -m quivra.cli'."""
    command = [sys.executable, "-m", "quivra.cli"] + args_list
    print(f"\nRunning CLI: {' '.join(command)}")

    env = os.environ.copy()
    # Determine project root (where pyproject.toml is)
    project_root = Path(__file__).resolve().parent.parent.parent
    src_dir = project_root / "src"  # Assuming src layout

    # Add CWD and src parent to PYTHONPATH so quivra and metrics can be imported
    # FIXED: Add parent of src (dummy_src_structure) to PYTHONPATH
    effective_cwd = cwd or project_root  # Default to project root if not specified
    python_path_dirs = [str(effective_cwd), str(src_dir.parent)]

    current_python_path = env.get("PYTHONPATH", "")
    if current_python_path:
        python_path_dirs.append(current_python_path)

    env["PYTHONPATH"] = os.pathsep.join(python_path_dirs)
    logger.debug(
        f"Using PYTHONPATH: {env['PYTHONPATH']}"
    )  # Requires logger import if used

    return subprocess.run(
        command, capture_output=True, text=True, check=False, cwd=effective_cwd, env=env
    )


@pytest.fixture
def dummy_src_structure(tmp_path: Path) -> Path:
    """Creates a minimal src/quivra and src/metrics structure in tmp_path."""
    src_dir = tmp_path / "src"
    quivra_pkg_dir = src_dir / "quivra"
    metrics_pkg_dir = src_dir / "metrics"

    quivra_pkg_dir.mkdir(parents=True, exist_ok=True)
    (quivra_pkg_dir / "__init__.py").touch()

    metrics_pkg_dir.mkdir(parents=True, exist_ok=True)
    (metrics_pkg_dir / "__init__.py").touch()

    # Copy actual cli.py and other necessary files to the dummy structure
    actual_src_quivra = Path(__file__).resolve().parent.parent.parent / "src" / "quivra"
    actual_src_metrics = (
        Path(__file__).resolve().parent.parent.parent / "src" / "metrics"
    )

    for f_name in [
        "cli.py",
        "config.py",
        "dag.py",
        "errors.py",
        "evaluator.py",
        "ingest.py",
        "log.py",
        "registry.py",
        "views.py",
    ]:
        if (actual_src_quivra / f_name).exists():
            shutil.copy(actual_src_quivra / f_name, quivra_pkg_dir / f_name)
        else:
            (
                quivra_pkg_dir / f_name
            ).touch()  # Create empty if not found, to avoid import errors

    # Copy builder if it exists
    builder_src_dir = actual_src_quivra / "builder"
    builder_tmp_dir = quivra_pkg_dir / "builder"
    if builder_src_dir.exists():
        shutil.copytree(builder_src_dir, builder_tmp_dir, dirs_exist_ok=True)
    else:
        builder_tmp_dir.mkdir(exist_ok=True)
        (builder_tmp_dir / "__init__.py").touch()

    # Copy actual metrics if they exist
    if actual_src_metrics.exists():
        for item in actual_src_metrics.iterdir():
            if item.is_file():
                shutil.copy(item, metrics_pkg_dir / item.name)
            elif item.is_dir():
                shutil.copytree(item, metrics_pkg_dir / item.name, dirs_exist_ok=True)
    return tmp_path  # Return the root tmp_path which contains src


@pytest.fixture
def valid_config_file_cli(dummy_src_structure: Path, sample_csv_path: Path) -> Path:
    """Creates a valid config file within the dummy_src_structure's tmp_path."""
    abs_csv_path = sample_csv_path.resolve()
    cfg_content_dict = {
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
    cfg_path = dummy_src_structure / "test_config.yaml"
    with open(cfg_path, "w") as f:
        yaml.dump(cfg_content_dict, f)

    # Ensure the dummy metric is available in the dummy metrics package
    metrics_tmp_dir = dummy_src_structure / "src" / "metrics"
    (metrics_tmp_dir / "dummy_metric_cli.py").write_text("""
import polars as pl
# Use relative import within the package structure expected by pkgutil
from quivra.registry import register

@register
class DataExistsInSlice:
    name = "data_exists_in_slice"; __doc__ = "Test doc"
    def __call__(self, df: pl.LazyFrame) -> int:
        schema = df.collect_schema() # Use collect_schema to avoid warning
        if not schema.names(): return 0
        try: return 0 if df.limit(1).collect().is_empty() else 1
        except Exception: return 0
""")
    return cfg_path


def test_cli_version(dummy_src_structure: Path):
    result = run_quivra_cli(["--version"], cwd=dummy_src_structure)
    assert result.returncode == 0
    assert "quivra 1.3.0" in result.stdout


def test_cli_list_metrics(dummy_src_structure: Path):
    metrics_dir = dummy_src_structure / "src" / "metrics"
    (metrics_dir / "another_dummy.py").write_text("""
from quivra.registry import register
@register
class MyCLITestMetric:
    '''My CLI test description.'''
    name = "my_cli_test_metric"
    def __call__(self, df): return 0
""")
    # Run CLI from the directory containing the 'src' folder
    result = run_quivra_cli(["--list-metrics"], cwd=dummy_src_structure)
    assert result.returncode == 0
    assert "Available Metrics" in result.stdout
    assert "my_cli_test_metric" in result.stdout
    assert "My CLI test description." in result.stdout


def test_cli_validate_only(valid_config_file_cli: Path):
    result = run_quivra_cli(
        ["-c", str(valid_config_file_cli.name), "--validate-only"],
        cwd=valid_config_file_cli.parent,
    )
    assert result.returncode == 0
    assert "Validation successful." in result.stdout  # Check log output


def test_cli_simple_run_console(valid_config_file_cli: Path):
    result = run_quivra_cli(
        ["-c", str(valid_config_file_cli.name)], cwd=valid_config_file_cli.parent
    )
    assert result.returncode == 0
    assert "estimator" in result.stdout
    assert "e1" in result.stdout
    assert "data_exists_in_slice" in result.stdout


def test_cli_simple_run_outfile(valid_config_file_cli: Path):
    out_file = valid_config_file_cli.parent / "results_cli.csv"
    result = run_quivra_cli(
        ["-c", str(valid_config_file_cli.name), "--out", str(out_file.name)],
        cwd=valid_config_file_cli.parent,
    )
    assert result.returncode == 0
    assert out_file.exists()
    content = out_file.read_text()
    assert (
        "column,metric,value,estimator" in content
        or "estimator,metric,value,column" in content
    )
    assert "data_exists_in_slice,1,e1" in content


def test_cli_multi_config(
    dummy_src_structure: Path,
    sample_csv_path: Path,
    sample_json_path: Path,
    config_file_factory,
):
    abs_csv_path = sample_csv_path.resolve()
    abs_json_path = sample_json_path.resolve()

    cfg1_path = config_file_factory(
        dummy_src_structure / "cfg1.yaml",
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
        dummy_src_structure / "cfg2.yaml",
        f"""
datasets:
  - name: ds2
    files: [{{alias: f2, path: "{str(abs_json_path)}"}}]
estimators:
  - name: est2
    dataset: ds2
    view: vertical-multi
    default_metrics: [data_exists_in_slice]
""",
    )
    metrics_tmp_dir = dummy_src_structure / "src" / "metrics"
    (metrics_tmp_dir / "data_exists_metric.py").write_text("""
import polars as pl; from quivra.registry import register
@register
class DataExistsInSlice:
    name="data_exists_in_slice"; __doc__="Test doc";
    def __call__(self,df): return 1
""")

    result = run_quivra_cli(
        ["-c", cfg1_path.name, "-c", cfg2_path.name], cwd=dummy_src_structure
    )
    assert result.returncode == 0
    assert "est1" in result.stdout
    assert "est2" in result.stdout


def test_cli_config_not_found(dummy_src_structure: Path):
    result = run_quivra_cli(["-c", "nonexistent.yaml"], cwd=dummy_src_structure)
    assert result.returncode != 0
    # Error might go to stderr or stdout depending on stage
    assert (
        "Config file not found" in result.stderr
        or "Config file not found" in result.stdout
    )


def test_cli_missing_config_arg(dummy_src_structure: Path):
    result = run_quivra_cli([], cwd=dummy_src_structure)
    assert result.returncode != 0
    assert "Argument -c/--config is required" in result.stderr


def test_cli_log_level(valid_config_file_cli: Path):
    result = run_quivra_cli(
        ["-c", str(valid_config_file_cli.name), "--log-level", "DEBUG"],
        cwd=valid_config_file_cli.parent,
    )
    assert result.returncode == 0
    # FIXED: Check for 4 spaces after DEBUG based on observed output
    assert "DEBUG    [" in result.stdout
