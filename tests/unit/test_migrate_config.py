from pathlib import Path

import yaml

from quivra.cli.migrate import migrate_config


def test_migrate_config_deprecated_views(tmp_path):
    # Create a config with deprecated view names
    config_file = tmp_path / "old_config.yaml"
    config_content = {
        "analysis_tasks": [
            {"name": "task1", "view": "slice_column_iterative", "dataset": "ds1"},
            {"name": "task2", "view": "grouped_column_iterative", "dataset": "ds1"},
            {
                "name": "task3",
                "view": "columns",  # Already new
                "dataset": "ds1",
            },
        ]
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration
    exit_code = migrate_config(config_file)
    assert exit_code == 0

    # Verify changes
    with open(config_file) as f:
        new_config = yaml.safe_load(f)

    # analysis_tasks renamed to validate
    assert "validate" in new_config
    assert "analysis_tasks" not in new_config

    tasks = new_config["validate"]
    # view renamed to scope
    assert tasks[0]["scope"] == "column_range"
    assert tasks[1]["scope"] == "per_group"
    # columns -> each_column (value mapping)
    assert tasks[2]["scope"] == "each_column"


def test_migrate_config_dry_run(tmp_path):
    # Create a config with deprecated view names
    config_file = tmp_path / "old_config.yaml"
    config_content = {
        "analysis_tasks": [
            {"name": "task1", "view": "slice_column_iterative", "dataset": "ds1"}
        ]
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration with dry_run=True
    exit_code = migrate_config(config_file, dry_run=True)
    assert exit_code == 0

    # Verify NO changes
    with open(config_file) as f:
        new_config = yaml.safe_load(f)

    assert "analysis_tasks" in new_config
    tasks = new_config["analysis_tasks"]
    assert tasks[0]["view"] == "slice_column_iterative"


def test_migrate_config_no_changes_needed(tmp_path):
    config_file = tmp_path / "new_config.yaml"
    config_content = {
        "validate": [{"name": "task1", "scope": "each_column", "dataset": "ds1"}]
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration
    exit_code = migrate_config(config_file)
    assert exit_code == 0

    # Verify content is same
    with open(config_file) as f:
        new_config = yaml.safe_load(f)
    assert new_config["validate"][0]["scope"] == "each_column"


def test_migrate_config_vocabulary(tmp_path):
    """Test full vocabulary migration: data_sources, analysis_tasks, default_metrics, view."""
    config_file = tmp_path / "legacy_vocab.yaml"
    config_content = {
        "data_sources": [{"name": "ds1", "path": "data.csv"}],
        "analysis_tasks": [
            {
                "name": "task1",
                "view": "column_global",
                "default_metrics": ["null_count"],
                "dataset": "ds1",
            }
        ],
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration
    exit_code = migrate_config(config_file)
    assert exit_code == 0

    # Verify changes
    with open(config_file) as f:
        new_config = yaml.safe_load(f)

    # Top level keys
    assert "sources" in new_config
    assert "data_sources" not in new_config
    assert "validate" in new_config
    assert "analysis_tasks" not in new_config

    # Task level keys
    task = new_config["validate"][0]
    assert "checks" in task
    assert "default_metrics" not in task
    assert task["checks"] == ["null_count"]

    assert "scope" in task
    assert "view" not in task
    assert task["scope"] == "each_column"  # column_global -> each_column
