from pathlib import Path

import yaml

from quivra.cli.migrate import migrate_config


def test_migrate_config_v1_to_v2(tmp_path):
    # Create a v1 config
    config_file = tmp_path / "v1_config.yaml"
    config_content = {
        "data_sources": [
            {"name": "ds1", "files": [{"alias": "f1", "path": "data.csv"}]}
        ],
        "analysis_tasks": [
            {
                "name": "task1",
                "dataset": "ds1",
                "scope": "table",
                "checks": ["row_count"],
                "thresholds": {"row_count": {"min": 100}},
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

    assert new_config["version"] == "0.2"
    # v0.2 uses data_sources
    assert "data_sources" in new_config

    # Verify structure matches v0.2 schema (normalization only for this case)
    assert len(new_config["data_sources"]) == 1
    assert new_config["data_sources"][0]["name"] == "ds1"

    assert "analysis_tasks" in new_config
    assert len(new_config["analysis_tasks"]) == 1
    task = new_config["analysis_tasks"][0]
    assert task["name"] == "task1"
    assert task["dataset"] == "ds1"
    assert "row_count" in task["checks"]


def test_migrate_config_dry_run(tmp_path):
    config_file = tmp_path / "v1_config.yaml"
    config_content = {
        "data_sources": [
            {"name": "ds1", "files": [{"alias": "f1", "path": "data.csv"}]}
        ],
        "analysis_tasks": [],
    }
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    # Run migration with dry_run=True
    exit_code = migrate_config(config_file, dry_run=True)
    assert exit_code == 0

    # Verify NO changes
    with open(config_file) as f:
        content = yaml.safe_load(f)

    assert "version" not in content
    assert "data_sources" in content


def test_migrate_already_v2(tmp_path):
    config_file = tmp_path / "v2_config.yaml"
    config_content = {"version": "2", "datasets": {}, "checks": {}}
    with open(config_file, "w") as f:
        yaml.dump(config_content, f)

    exit_code = migrate_config(config_file)
    assert exit_code == 0
