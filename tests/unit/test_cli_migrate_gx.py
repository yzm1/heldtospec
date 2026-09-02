import argparse
import json
from pathlib import Path

import pytest
import yaml

from heldtospec.cli.migrate import migrate_gx, register_migrate_commands


@pytest.fixture
def sample_gx_suite_file(tmp_path):
    """Creates a sample GX suite JSON file."""
    suite_data = {
        "expectation_suite_name": "test_suite",
        "meta": {"great_expectations_version": "0.13.0"},
        "expectations": [
            {
                "expectation_type": "expect_column_values_to_not_be_null",
                "kwargs": {"column": "user_id"},
                "meta": {},
            },
            {
                "expectation_type": "expect_table_row_count_to_be_between",
                "kwargs": {"min_value": 100, "max_value": 1000},
                "meta": {},
            },
        ],
        "data_asset_type": "Dataset",
    }
    p = tmp_path / "suite.json"
    p.write_text(json.dumps(suite_data), encoding="utf-8")
    return p


def test_migrate_gx_cli_basic(sample_gx_suite_file, tmp_path):
    """Basic GX suite migration via the CLI entry point.

    This asserted the defect twice over. It required `column` and the `min`/
    `max` bounds to appear inside `parameters` - and `column_null_percentage`
    and `row_count` accept no parameters at all, so the config it was pinning
    failed on every check the moment it was run:

        Metric 'column_null_percentage' does not accept 'column', 'max'.
            It accepts: no parameters.
        Metric 'row_count' does not accept 'min', 'max'.
            It accepts: no parameters.

    A previous pass had already corrected the *shape* of a check entry here
    (see the comment it left) without noticing that what was being put inside
    it was two different things. Thresholds belong in the task's `thresholds` /
    `column_thresholds` maps; a column is addressed by `scope: each_column`
    plus `column_metrics`. The intent is unchanged - both expectations must
    survive with their bounds - so the assertions follow the values to where
    the config language puts them.
    """
    output_path = tmp_path / "heldtospec_config.yaml"

    exit_code = migrate_gx(sample_gx_suite_file, output_path)

    assert exit_code == 0
    assert output_path.exists()

    data = yaml.safe_load(output_path.read_text())
    assert data["version"] == "v0.2"

    # One column expectation and one table expectation need different scopes,
    # so they land in two tasks.
    tasks = {task["name"]: task for task in data["analysis_tasks"]}
    assert set(tasks) == {"test_suite_columns", "test_suite_table"}

    columns = tasks["test_suite_columns"]
    assert columns["scope"] == "each_column"
    assert columns["column_metrics"] == [
        {"cols": ["user_id"], "metrics": ["column_null_percentage"]}
    ]
    assert columns["column_thresholds"] == {
        "user_id": {"column_null_percentage": {"max": 0.0}}
    }

    table = tasks["test_suite_table"]
    assert table["scope"] == "table"
    assert table["checks"] == ["row_count"]
    assert table["thresholds"] == {"row_count": {"min": 100, "max": 1000}}


def test_migrate_gx_every_emitted_parameter_is_accepted(sample_gx_suite_file, tmp_path):
    """The property behind the rewrite above: nothing in `parameters` may be a
    name its metric would reject."""
    from heldtospec.metric_loader import discover_and_load_all_metrics
    from heldtospec.registry import get_all_metrics, get_metric_metadata

    discover_and_load_all_metrics()
    registry = get_all_metrics()

    output_path = tmp_path / "c.yaml"
    assert migrate_gx(sample_gx_suite_file, output_path) == 0
    data = yaml.safe_load(output_path.read_text())

    emitted = []
    for task in data["analysis_tasks"]:
        for check in task.get("checks", []):
            emitted.append(check)
        for rule in task.get("column_metrics", []):
            emitted.extend(rule["metrics"])

    assert emitted, "the migration emitted no checks at all"
    problems = []
    for check in emitted:
        name = check if isinstance(check, str) else check["name"]
        params = {} if isinstance(check, str) else check.get("parameters", {})
        if name not in registry:
            problems.append(f"{name} is not a registered metric")
            continue
        declared = set((get_metric_metadata(name).parameters or {}).keys())
        undeclared = sorted(set(params) - declared)
        if undeclared:
            problems.append(f"{name} would reject {undeclared}")
    assert not problems, problems


def test_migrate_gx_output_is_loadable(sample_gx_suite_file, tmp_path):
    """The migrated config must be one heldtospec accepts."""
    import yaml as _yaml

    from heldtospec.config import RootConfig

    output_path = tmp_path / "c.yaml"
    assert migrate_gx(sample_gx_suite_file, output_path) == 0
    RootConfig.model_validate(_yaml.safe_load(output_path.read_text()))


def test_migrate_gx_cli_file_not_found(tmp_path):
    """Test CLI handles missing input file."""
    missing_file = tmp_path / "nonexistent.json"
    output_path = tmp_path / "out.yaml"

    # Should probably raise or return non-zero.
    # GXParser currently raises generic Exception or FileNotFoundError
    # migrate_gx catches Exception and returns 1

    exit_code = migrate_gx(missing_file, output_path)
    assert exit_code == 1


def test_migrate_gx_cli_invalid_json(tmp_path):
    """Test CLI handles invalid JSON."""
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{ broken json", encoding="utf-8")
    output_path = tmp_path / "out.yaml"

    exit_code = migrate_gx(bad_file, output_path)
    assert exit_code == 1


def test_cli_dispatch_structure():
    """Test that CLI subparsers are registered correctly."""
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command")

    # Emulate main.py structure where it calls register
    # But register_migrate_commands adds 'migrate' parser itself
    register_migrate_commands(subparsers)

    # Test 'migrate config' command parsing
    args = parser.parse_args(["migrate", "config", "test.yaml"])
    assert args.migrate_type == "config"
    assert args.config == Path("test.yaml")
    assert hasattr(args, "func")

    # Test 'migrate gx' command parsing
    args_gx = parser.parse_args(["migrate", "gx", "suite.json", "-o", "out.yaml"])
    assert args_gx.migrate_type == "gx"
    assert args_gx.suite == Path("suite.json")
    assert args_gx.output == Path("out.yaml")
    assert hasattr(args_gx, "func")


def test_migrate_gx_cli_preview(sample_gx_suite_file, capsys):
    """Test using --preview flag."""
    # We call migrate_gx directly with dry_run=True, simulating the CLI args
    exit_code = migrate_gx(sample_gx_suite_file, output_path=None, dry_run=True)

    assert exit_code == 0

    # Check stdout for preview content
    captured = capsys.readouterr()
    # It might print to stdout directly or via rich.console (which writes to stdout)
    # The current implementation uses rich Console() or print() fallback.

    # We look for YAML keys in output
    assert "version:" in captured.out
    assert "analysis_tasks:" in captured.out
    assert "checks:" in captured.out


def test_migrate_gx_cli_missing_output(sample_gx_suite_file):
    """Test failure when output is missing and not in preview mode."""
    exit_code = migrate_gx(sample_gx_suite_file, output_path=None, dry_run=False)
    assert exit_code == 1
