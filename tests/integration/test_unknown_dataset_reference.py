"""A task naming a dataset that doesn't exist must fail the run.

Tasks whose data source is missing from the cache were marked SKIPPED, and the
final-status calculation explicitly excludes SKIPPED tasks from the failure
check. So a config where every task had a typo'd `dataset:` skipped everything
and still exited 0, having computed no metrics at all - CI goes green while
nothing was checked.

The same distinction drawn in dag.py applies: a dataset that is DEFINED but
failed to load is a degradation decision and may legitimately be skipped; a
dataset name that appears nowhere in the config is a typo and is an error.

Note this was already fixed for `--plan` (the dry-run path) but not for actual
execution, so the two disagreed.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from heldtospec.errors import ExitCode


def _run(tmp_path: Path, config: str) -> subprocess.CompletedProcess:
    (tmp_path / "d.csv").write_text("a\n1\n2\n", encoding="utf-8")
    cfg = tmp_path / "c.yaml"
    cfg.write_text(config, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(cfg)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**os.environ, "COLUMNS": "300"},
    )


def test_unknown_dataset_fails_the_run(tmp_path):
    result = _run(
        tmp_path,
        """
sources: [{name: real_ds, files: [{alias: a, path: d.csv}]}]
validate:
  - {name: q, dataset: MISSPELLED_ds, scope: each_column, checks: [row_count]}
""",
    )
    assert result.returncode != 0, (
        "a task referencing an undefined dataset must not exit 0\n"
        f"stdout={result.stdout[-500:]}"
    )
    combined = result.stdout + result.stderr
    assert "MISSPELLED_ds" in combined
    assert "real_ds" in combined, "the error should list the defined sources"


def test_defined_but_unloadable_dataset_is_still_skipped(tmp_path):
    """Degradation continues healthy work but reports partial completion."""
    result = _run(
        tmp_path,
        """
sources:
  - {name: good_ds, files: [{alias: a, path: d.csv}]}
  - {name: bad_ds,  files: [{alias: b, path: does_not_exist.csv}]}
degradation: {continue_on_error: true}
validate:
  - {name: t_good, dataset: good_ds, scope: each_column, checks: [row_count]}
  - {name: t_bad,  dataset: bad_ds,  scope: each_column, checks: [row_count]}
""",
    )
    assert result.returncode == ExitCode.PARTIAL_SUCCESS, (
        "a healthy task should run while the sibling source failure remains "
        f"observable under continue_on_error\nstdout={result.stdout[-500:]}"
    )
    assert "t_good" in result.stdout + result.stderr


def test_healthy_config_is_unaffected(tmp_path):
    result = _run(
        tmp_path,
        """
sources: [{name: ds, files: [{alias: a, path: d.csv}]}]
validate:
  - {name: q, dataset: ds, scope: each_column, checks: [row_count]}
""",
    )
    assert result.returncode == 0
    assert "row_count" in result.stdout


@pytest.mark.parametrize("validation_flag", ["--plan", "--validate-config"])
def test_validation_modes_and_run_agree_on_unknown_dataset(tmp_path, validation_flag):
    """Every data-free validation path rejects an unknown dataset reference."""
    (tmp_path / "d.csv").write_text("a\n1\n", encoding="utf-8")
    cfg = tmp_path / "c.yaml"
    cfg.write_text(
        """
sources: [{name: real_ds, files: [{alias: a, path: d.csv}]}]
validate:
  - {name: q, dataset: MISSPELLED_ds, scope: each_column, checks: [row_count]}
""",
        encoding="utf-8",
    )
    validated = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(cfg), validation_flag],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    executed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(cfg)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert validated.returncode != 0
    assert executed.returncode != 0
    assert "MISSPELLED_ds" in validated.stdout + validated.stderr
    assert (validated.returncode == 0) == (executed.returncode == 0), (
        f"{validation_flag} and execution disagree: "
        f"validation={validated.returncode}, run={executed.returncode}"
    )
