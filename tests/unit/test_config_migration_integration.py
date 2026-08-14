import logging
from pathlib import Path

import pytest
import yaml

from quivra.cli.main import load_configs_from_paths
from quivra.config import RootConfig
from quivra.config.versioning import ConfigMigrator, SchemaVersion


@pytest.fixture
def legacy_config_file(tmp_path):
    """Creates a legacy (v0.1) config file."""
    config_data = {
        "metrics": {"my_metric": {"type": "row_count", "params": {"min": 10}}},
        "data": {"source": "data.csv"},
    }
    # Explicitly lacking 'version'
    p = tmp_path / "legacy_config.yaml"
    p.write_text(yaml.dump(config_data), encoding="utf-8")
    return p


@pytest.fixture
def v0_2_config_file(tmp_path):
    """Creates a v0.2 config file."""
    config_data = {
        "version": "0.2",
        "analysis_tasks": [  # Use analysis_tasks, not tasks, to match RootConfig
            {
                "name": "default_task",
                "checks": [{"name": "row_count", "parameters": {"min": 10}}],
                # `data_sources` is a RootConfig-level key, not a task key; it
                # was silently dropped here. `dataset` is the real task field.
                "dataset": "ds1",
                "scope": "table",
            }
        ],
    }
    p = tmp_path / "v0_2_config.yaml"
    p.write_text(yaml.dump(config_data), encoding="utf-8")
    return p


def test_load_legacy_config_migrates(legacy_config_file):
    """Test that loading a legacy config triggers migration."""
    # When loading via CLI helper
    root_config = load_configs_from_paths([legacy_config_file])

    # It should have been migrated to have at least one task
    assert root_config.analysis_tasks
    task = root_config.analysis_tasks[0]

    # Check if task generated name
    assert task.data_source_name == "default_source"

    # Check if metrics are preserved
    # We migrated 'metrics' dict to 'default_metrics' list (aliased as checks/AnalysisTask.default_metrics)
    assert task.default_metrics
    # Find the row_count metric
    found = False
    for m in task.default_metrics:
        # It's either a string or ParameterizedMetric
        # The migration creates dicts which validate to ParameterizedMetric
        if hasattr(m, "name") and m.name == "row_count":
            found = True
            if m.parameters:
                assert m.parameters["min"] == 10
            break
    assert found


def test_load_v0_2_config_no_migration(v0_2_config_file, caplog):
    """Test that loading a current version config triggers no migration."""
    with caplog.at_level(logging.INFO):
        root_config = load_configs_from_paths([v0_2_config_file])

    # Should be loaded correctly
    assert root_config.analysis_tasks

    # Should not see migration logs
    assert "Attempting migration" not in caplog.text
    assert "Successfully migrated" not in caplog.text


def test_version_explicitly_set_in_legacy(tmp_path):
    """Test legacy config with explicit older version."""
    config_data = {
        "version": "0.1",
        "metrics": {"m1": {"type": "completeness", "column": "id"}},
    }
    p = tmp_path / "explicit_legacy.yaml"
    p.write_text(yaml.dump(config_data), encoding="utf-8")

    root_config = load_configs_from_paths([p])

    assert root_config.analysis_tasks
    assert root_config.analysis_tasks[0].default_metrics
