"""A migrated config must declare the version it was migrated to.

`ConfigMigrator.migrate` tracked the version it reached in a local `current_v`
and never wrote it back. The only code that set the key was
`MigrationV0_1ToV0_2.apply`, and only when it was absent:

    if "version" not in data:
        data["version"] = "0.2"

So a config declaring `version: "0.1"` -- exactly the input that migration
exists for -- came out still declaring 0.1. The file then misreported itself:
`detect_version` on the output returned the pre-migration value, so every
later load migrated it again from scratch, and `migrate config` could be run
any number of times without the declaration ever advancing.

This is the same shape as the defect already recorded in that module's
comments, where `target_version` said 0.3 while `apply()` stamped 0.2: the
declared version and the produced version disagreeing.
"""

import subprocess
import sys

import polars as pl
import pytest
import yaml

LEGACY = """version: "0.1"
datasets:
  - name: main
    files:
      - alias: main
        path: {path}
estimators:
  - name: t
    dataset: main
    view: table
    checks:
      - row_count
    thresholds:
      row_count: {{min: 1}}
"""


@pytest.fixture
def legacy_config(tmp_path):
    data = tmp_path / "d.csv"
    pl.DataFrame({"v": range(50)}).write_csv(data)
    config = tmp_path / "old.yaml"
    config.write_text(LEGACY.format(path=data))
    return config


def _migrate(config, destination):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "migrate",
            "config",
            str(config),
            "--output",
            str(destination),
        ],
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_the_output_declares_the_version_it_was_migrated_to(legacy_config, tmp_path):
    destination = tmp_path / "new.yaml"

    assert _migrate(legacy_config, destination).returncode == 0
    assert yaml.safe_load(destination.read_text())["version"] == "0.2"


def test_the_input_really_did_declare_the_older_version(legacy_config):
    """Guard: if the fixture stopped saying 0.1 the test above proves nothing."""
    assert yaml.safe_load(legacy_config.read_text())["version"] == "0.1"


def test_migrating_the_output_again_leaves_it_alone(legacy_config, tmp_path):
    once = tmp_path / "once.yaml"
    twice = tmp_path / "twice.yaml"

    _migrate(legacy_config, once)
    assert _migrate(once, twice).returncode == 0

    assert yaml.safe_load(twice.read_text())["version"] == "0.2"


def test_migration_preserves_what_the_config_computes(legacy_config, tmp_path):
    """A version stamp is worthless if the checks changed underneath it."""
    destination = tmp_path / "new.yaml"
    _migrate(legacy_config, destination)

    def results(config, out):
        subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec",
                "--config",
                str(config),
                "--format",
                "json",
                "--out",
                str(out),
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        import json

        rows = json.loads(out.read_text())
        assert rows, "no metrics computed, so agreement proves nothing"
        return sorted((r["task_name"], r["metric"], repr(r["value"])) for r in rows)

    before = results(legacy_config, tmp_path / "before.json")
    after = results(destination, tmp_path / "after.json")
    assert before == after
