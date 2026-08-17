import argparse
import json
from pathlib import Path

import pytest
import yaml

from quivra.cli.migrate import migrate_gx, register_migrate_commands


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
    """Test basic GX suite migration via CLI."""
    output_path = tmp_path / "quivra_config.yaml"

    exit_code = migrate_gx(sample_gx_suite_file, output_path)

    assert exit_code == 0
    assert output_path.exists()

    # Verify content
    data = yaml.safe_load(output_path.read_text())
    assert data["version"] == "v0.2"
    assert "analysis_tasks" in data

    task = data["analysis_tasks"][0]
    checks = task["checks"]
    assert len(checks) == 2

    # The generator used to emit `{"metric_name": {params}}`, and this test
    # asserted that shape - so it passed while every GX migration produced a
    # config quivra refuses to load. ParameterizedMetric requires
    # `{name, parameters}`, which is what the docs and every example use. The
    # intent below is unchanged: the parameters must carry through.
    def _find(name):
        for check in checks:
            if isinstance(check, dict) and check.get("name") == name:
                return check
            if check == name:  # a metric with no parameters is just its name
                return {"name": name, "parameters": {}}
        return None

    not_null = _find("column_null_percentage")
    assert not_null is not None, f"column_null_percentage missing from {checks}"
    assert not_null["parameters"]["column"] == "user_id"

    row_count = _find("row_count")
    assert row_count is not None, f"row_count missing from {checks}"
    assert row_count["parameters"]["min"] == 100
    assert row_count["parameters"]["max"] == 1000


def test_migrate_gx_output_is_loadable(sample_gx_suite_file, tmp_path):
    """The migrated config must be one quivra accepts."""
    import yaml as _yaml

    from quivra.config import RootConfig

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
