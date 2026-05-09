import shutil
from pathlib import Path

import pytest
import yaml

from quivra.cli.migrate import migrate_config
from quivra.config.versioning import CURRENT_CONFIG_VERSION, SchemaVersion


@pytest.fixture
def legacy_config_file(tmp_path):
    """Creates a legacy (v0.1) config file."""
    config_data = {
        "metrics": {"row_count": {"type": "row_count", "params": {"min": 10}}},
        "data": {"source": "data.csv"},
    }
    p = tmp_path / "legacy.yaml"
    p.write_text(yaml.dump(config_data), encoding="utf-8")
    return p


@pytest.fixture
def v02_config_file(tmp_path):
    """Creates a config file already at the current target version (v0.3)."""
    config_data = {
        "version": "0.3",
        "analysis_tasks": [
            {
                "name": "default_legacy_task",
                "checks": [{"name": "row_count", "parameters": {"min": 10}}],
                "data_sources": [
                    {
                        "name": "default_source",
                        "files": [{"alias": "main", "path": "data.csv"}],
                    }
                ],
                "dataset": "default_source",
                "scope": "table",
            }
        ],
    }
    p = tmp_path / "v03.yaml"
    p.write_text(yaml.dump(config_data), encoding="utf-8")
    return p


def test_migrate_cli_legacy_to_current(legacy_config_file):
    """Test standard migration execution."""
    exit_code = migrate_config(legacy_config_file, backup=False)
    assert exit_code == 0

    # Reload and verify
    data = yaml.safe_load(legacy_config_file.read_text())
    assert data["version"] == "0.2"
    assert "analysis_tasks" in data
    assert "metrics" not in data


def test_migrate_cli_backup(legacy_config_file):
    """Test backup creation."""
    exit_code = migrate_config(legacy_config_file, backup=True)
    assert exit_code == 0

    # Check backup exists and is original
    backup_path = legacy_config_file.with_suffix(".yaml.bak")
    assert backup_path.exists()

    original_data = yaml.safe_load(backup_path.read_text())
    assert "metrics" in original_data
    assert "version" not in original_data


def test_migrate_cli_dry_run(legacy_config_file):
    """Test dry run does not modify file."""
    original_content = legacy_config_file.read_text()
    exit_code = migrate_config(legacy_config_file, dry_run=True)
    assert exit_code == 0

    assert legacy_config_file.read_text() == original_content


def test_migrate_cli_output_path(legacy_config_file, tmp_path):
    """Test outputting to a new file."""
    out_path = tmp_path / "migrated.yaml"
    exit_code = migrate_config(legacy_config_file, output_path=out_path)
    assert exit_code == 0

    assert out_path.exists()
    assert legacy_config_file.read_text() != out_path.read_text()  # Original untouched

    data = yaml.safe_load(out_path.read_text())
    assert data["version"] == "0.2"


def test_migrate_cli_idempotency(v02_config_file, caplog):
    """Test executing on already migrated file."""
    import logging

    with caplog.at_level(logging.INFO):
        exit_code = migrate_config(v02_config_file)

    assert exit_code == 0
    assert "No migration needed" in caplog.text
