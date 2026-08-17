from pathlib import Path

import yaml

from quivra.cli.migrate import migrate_config


def test_migrate_config_v1_to_v2(tmp_path):
    # A genuinely legacy config: top-level `data`/`metrics`, no version.
    #
    # This used to hold `data_sources`/`analysis_tasks` - a modern config -
    # and passed only because every unversioned config was labelled v0.1 and
    # then stamped "0.2". It was testing the version stamp, not a migration.
    config_file = tmp_path / "v1_config.yaml"
    config_content = {
        "data": {"source": "data.csv"},
        "metrics": {"rows": {"type": "row_count", "params": {}}},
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

    # The legacy shape carries no names, so the migration supplies its own.
    assert len(new_config["data_sources"]) == 1
    assert new_config["data_sources"][0]["name"] == "default_source"
    assert new_config["data_sources"][0]["files"] == [
        {"alias": "main", "path": "data.csv"}
    ]

    assert "analysis_tasks" in new_config
    assert len(new_config["analysis_tasks"]) == 1
    task = new_config["analysis_tasks"][0]
    assert task["name"] == "default_legacy_task"
    assert task["dataset"] == "default_source"
    assert task["checks"] == [{"name": "row_count", "parameters": {}}]

    # And the result must actually load.
    from quivra.cli.config_loader import load_configs_from_paths

    assert load_configs_from_paths([config_file]).analysis_tasks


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
    """An already-current config is a no-op.

    This used to declare `version: "2"`, which is not the current version by
    any reading - CURRENT_CONFIG_VERSION is v0.2, the migration stamps "0.2",
    and the shipped examples say "0.2". It passed only because ConfigMigrator
    hardcoded a target of 0.3 that agreed with nothing.
    """
    config_file = tmp_path / "v2_config.yaml"
    config_content = {"version": "0.2", "datasets": {}, "checks": {}}
    original = yaml.dump(config_content)
    config_file.write_text(original, encoding="utf-8")

    assert migrate_config(config_file) == 0
    assert config_file.read_text(encoding="utf-8") == original


def test_migrate_refuses_a_config_newer_than_supported(tmp_path, caplog):
    """It logged "newer than supported ... proceeding without migration" and
    then wrote the file out anyway - round-tripping a config it admits it does
    not understand through yaml.dump, losing every comment in it, to produce a
    file identical in meaning."""
    import logging

    config_file = tmp_path / "future.yaml"
    original = '# a comment worth keeping\nversion: "99.0"\nsources: []\n'
    config_file.write_text(original, encoding="utf-8")

    with caplog.at_level(logging.ERROR):
        assert migrate_config(config_file) == 1

    assert "newer than this version of quivra supports" in caplog.text
    assert config_file.read_text(encoding="utf-8") == original
