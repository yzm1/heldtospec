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

    tasks = new_config["analysis_tasks"]
    assert tasks[0]["view"] == "column_range"
    assert tasks[1]["view"] == "per_group"
    assert tasks[2]["view"] == "each_column"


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

    tasks = new_config["analysis_tasks"]
    assert tasks[0]["view"] == "slice_column_iterative"


def test_migrate_config_no_changes_needed(tmp_path):
    config_file = tmp_path / "new_config.yaml"
    config_content = {
        "analysis_tasks": [{"name": "task1", "view": "each_column", "dataset": "ds1"}]
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration
    exit_code = migrate_config(config_file)
    assert exit_code == 0

    # Verify content is same
    with open(config_file) as f:
        new_config = yaml.safe_load(f)
    assert new_config["analysis_tasks"][0]["view"] == "each_column"
