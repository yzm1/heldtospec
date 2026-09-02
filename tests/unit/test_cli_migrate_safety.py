"""`heldtospec migrate` must not destroy the input, and must emit loadable configs.

`migrate config my.yaml` overwrote the input in place, and `--backup` defaulted
to off, so the original was gone::

    backup created: 0 file(s)
    original preserved: NO - OVERWRITTEN

`migrate gx` reported "Supported Expectations: 3" and exit 0 while writing a
config heldtospec refuses to load - the same `{metric_name: {...}}` shorthand
found in infer/generator.py and the builder, this being the third generator
with it.
"""

import json

import pytest
import yaml

from heldtospec.config import RootConfig

V02_CONFIG = """version: "0.2"
sources:
  - name: d
    files: [{alias: main, path: d.csv}]
validate:
  - name: t
    dataset: d
    scope: table
    checks: [row_count]
"""

# A genuinely legacy config - top-level `data`/`metrics`, no version. The
# backup tests need input that is actually rewritten: a config already at the
# current version is now left untouched (nothing is destroyed, so nothing needs
# backing up), which used not to be true.
LEGACY_CONFIG = """data:
  source: d.csv
metrics:
  rows:
    type: row_count
"""


@pytest.fixture
def config_file(tmp_path):
    path = tmp_path / "old.yaml"
    path.write_text(LEGACY_CONFIG, encoding="utf-8")
    return path


class TestMigrateDoesNotDestroyTheInput:
    def test_in_place_migration_keeps_a_backup(self, config_file):
        from heldtospec.cli.migrate import migrate_config

        original = config_file.read_text(encoding="utf-8")
        assert migrate_config(config_file) == 0

        backup = config_file.with_suffix(".yaml.bak")
        assert backup.exists(), "the input was overwritten with no backup"
        assert backup.read_text(encoding="utf-8") == original

    def test_no_backup_opts_out(self, config_file):
        from heldtospec.cli.migrate import migrate_config

        assert migrate_config(config_file, no_backup=True) == 0
        assert not config_file.with_suffix(".yaml.bak").exists()

    def test_output_path_leaves_the_input_alone(self, config_file, tmp_path):
        """Nothing is destroyed, so nothing needs backing up."""
        from heldtospec.cli.migrate import migrate_config

        original = config_file.read_text(encoding="utf-8")
        out = tmp_path / "new.yaml"

        assert migrate_config(config_file, output_path=out) == 0
        assert config_file.read_text(encoding="utf-8") == original
        assert out.exists()
        assert not config_file.with_suffix(".yaml.bak").exists()

    def test_dry_run_writes_nothing(self, config_file):
        from heldtospec.cli.migrate import migrate_config

        original = config_file.read_text(encoding="utf-8")
        assert migrate_config(config_file, dry_run=True) == 0
        assert config_file.read_text(encoding="utf-8") == original
        assert not config_file.with_suffix(".yaml.bak").exists()


class TestMigratedConfigsLoad:
    def test_a_migrated_config_still_loads(self, config_file):
        from heldtospec.cli.migrate import migrate_config

        assert migrate_config(config_file) == 0
        RootConfig.model_validate(
            yaml.safe_load(config_file.read_text(encoding="utf-8"))
        )

    def test_gx_migration_produces_a_loadable_config(self, tmp_path):
        """It reported success while writing something heldtospec refuses to load."""
        from heldtospec.migrate.gx.generator import generate_config
        from heldtospec.migrate.gx.parser import GXParser

        suite_path = tmp_path / "suite.json"
        suite_path.write_text(
            json.dumps(
                {
                    "expectation_suite_name": "my_suite",
                    "expectations": [
                        {
                            "expectation_type": "expect_column_values_to_not_be_null",
                            "kwargs": {"column": "id"},
                        },
                        {
                            "expectation_type": "expect_table_row_count_to_be_between",
                            "kwargs": {"min_value": 1},
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        suite = GXParser().parse_file(str(suite_path))
        result = generate_config(suite, source_name="s", file_path="d.csv")

        RootConfig.model_validate(result.config)  # must not raise

    def test_gx_checks_use_the_documented_form(self, tmp_path):
        from heldtospec.migrate.gx.generator import generate_config
        from heldtospec.migrate.gx.parser import GXParser

        suite_path = tmp_path / "suite.json"
        suite_path.write_text(
            json.dumps(
                {
                    "expectation_suite_name": "s",
                    "expectations": [
                        {
                            "expectation_type": "expect_column_values_to_not_be_null",
                            "kwargs": {"column": "id"},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        suite = GXParser().parse_file(str(suite_path))
        config = generate_config(suite, source_name="s", file_path="d.csv").config

        for task in config["analysis_tasks"]:
            for check in task.get("checks", []):
                if isinstance(check, dict):
                    assert "name" in check, f"shorthand check emitted: {check}"
