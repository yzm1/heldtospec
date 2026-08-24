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

    # These asserted strings that appear nowhere in src/ - `grep -rn` finds
    # zero occurrences of either - so the test passed no matter what the loader
    # logged. The message the migrator actually emits is "Migrating config
    # from <v> to <v>".
    assert "Migrating config from" not in caplog.text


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


# --- Added by the config/versioning.py audit -------------------------------
#
# `MigrationV0_1ToV0_2` declared `target_version = SchemaVersion(0, 3)` while
# `apply()` stamps "0.2", and the engine trusts the declaration - it sets
# current_v to the declared target and stops. With one migration registered
# that only produced a self-contradictory log line:
#
#   Migrating config from v0.1 to v0.3...
#   Applying migration: Normalization to v0.2 (v0.1 -> v0.3)
#
# but it silently drops a step as soon as a second migration exists.
#
# `ConfigMigrator` also hardcoded 0.3 as its target while CURRENT_CONFIG_VERSION
# said 0.2, so `--migrate-config` on an up-to-date file reported "Migrating
# ok.yaml from v0.2 to v0.3", took a backup and rewrote it - every run.


class TestTheDeclaredTargetMatchesWhatIsProduced:
    def test_the_migration_lands_where_it_says(self):

        migrator = ConfigMigrator()
        migration = migrator._migrations_map[SchemaVersion(0, 1)]
        produced = migration.apply({"data": {"source": "s.csv"}, "metrics": {}})
        assert str(migration.target_version) == f"v{produced['version']}"

    def test_the_chain_does_not_skip_a_later_migration(self):
        """The failure the mismatch causes, with a second migration present."""
        from quivra.config.versioning import (
            ALL_MIGRATIONS,
            Migration,
            register_migration,
        )

        applied = []

        @register_migration
        class _M23(Migration):
            source_version = SchemaVersion(0, 2)
            target_version = SchemaVersion(0, 3)
            description = "0.2 -> 0.3"

            def apply(self, data):
                applied.append("0.2->0.3")
                data["version"] = "0.3"
                return data

        try:
            migrator = ConfigMigrator(target_version=SchemaVersion(0, 3))
            out = migrator.migrate(
                {"data": {"source": "s.csv"}, "metrics": {"r": "row_count"}}
            )
            assert applied == ["0.2->0.3"], (
                "a legacy config skipped the 0.2 -> 0.3 migration"
            )
            assert out["version"] == "0.3"
        finally:
            ALL_MIGRATIONS.remove(_M23)


class TestOneSourceOfTruthForTheTarget:
    def test_the_default_target_is_the_module_constant(self):
        from quivra.config.versioning import CURRENT_CONFIG_VERSION

        assert ConfigMigrator().target_version == CURRENT_CONFIG_VERSION

    def test_an_up_to_date_config_is_not_rewritten(self, tmp_path, caplog):
        """It used to back up and rewrite the file on every run."""
        from quivra.cli.migrate import migrate_config

        config = tmp_path / "ok.yaml"
        original = 'version: "0.2"\nsources: []\n'
        config.write_text(original, encoding="utf-8")

        with caplog.at_level(logging.INFO):
            assert migrate_config(config) == 0

        assert "No migration needed" in caplog.text
        assert not (tmp_path / "ok.yaml.bak").exists(), "took a needless backup"
        assert config.read_text(encoding="utf-8") == original


class TestModernConfigsAreNotCalledLegacy:
    def test_an_unversioned_modern_config_is_current(self):
        from quivra.config.versioning import CURRENT_CONFIG_VERSION

        detected = ConfigMigrator().detect_version({"sources": [], "validate": []})
        assert detected == CURRENT_CONFIG_VERSION

    def test_a_legacy_config_is_still_legacy(self):

        assert ConfigMigrator().detect_version(
            {"data": {}, "metrics": {}}
        ) == SchemaVersion(0, 1)

    def test_loading_a_modern_config_announces_no_migration(self, tmp_path, caplog):
        """Every load of a modern file used to log "Migrating config from
        v0.1" and then migrate nothing."""
        data = tmp_path / "d.csv"
        data.write_text("v\n1\n2\n", encoding="utf-8")
        config = tmp_path / "c.yaml"
        config.write_text(
            f"""sources:
  - name: s
    files: [{{alias: main, path: {data}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
""",
            encoding="utf-8",
        )
        with caplog.at_level(logging.INFO):
            load_configs_from_paths([config])
        assert "Migrating config from" not in caplog.text


def test_the_api_versioning_doc_example_loads(tmp_path):
    """docs/API_VERSIONING.md ships a config; it must parse."""
    doc = Path("docs/API_VERSIONING.md").read_text(encoding="utf-8")
    start = doc.index('version: "v0.2"')
    block = doc[start : doc.index("```", start)]

    data = tmp_path / "data.csv"
    data.write_text("v\n1\n2\n", encoding="utf-8")
    config = tmp_path / "doc.yaml"
    config.write_text(
        block.replace("path: data.csv", f"path: {data}"), encoding="utf-8"
    )

    root = load_configs_from_paths([config])
    assert len(root.data_sources) == 1
    assert len(root.analysis_tasks) == 1
