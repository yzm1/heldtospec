"""`--plan` and `--validate-config` exit 0 or 1, and the docs must say so.

The exit-code table in `docs/CLI.md` describes a *run*: `1` for a
configuration error, `2` for a data-loading error, and so on. Neither preview
command follows it. Both return a flat `0` or `1`, so a missing data file --
which a run reports as `2` -- comes back as `1` from `--plan`.

Found by following the next steps `heldtospec init` prints. The generated config
warns that the placeholder path makes "a run exit 2", and step 3 tells the
user to run `--plan`, which exits 1. Both statements are true and they read
as a contradiction.

The behaviour is left alone: a preview answers "would this run?", and one
failure code is easier to script against than a classification it cannot
always make. What was missing is the sentence saying so.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
CLI_DOC = REPO_ROOT / "docs" / "CLI.md"


@pytest.fixture
def config_with_a_missing_source(tmp_path: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        """sources:
  - name: s
    files: [{alias: a, path: absent.csv}]
validate:
  - name: t
    dataset: s
    scope: table
    checks: [row_count]
"""
    )
    return path


def _exit_code(config: Path, *flags: str) -> int:
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
        cwd=str(config.parent),
        capture_output=True,
        timeout=300,
    ).returncode


def test_a_run_reports_a_missing_file_as_a_data_error(config_with_a_missing_source):
    """The table's own claim, checked."""
    assert _exit_code(config_with_a_missing_source) == 2


def test_plan_reports_the_same_fault_as_a_flat_failure(config_with_a_missing_source):
    assert _exit_code(config_with_a_missing_source, "--plan") == 1, (
        "--plan now distinguishes failure kinds. That may be an improvement, "
        "but docs/CLI.md says it returns a flat 0 or 1 and that sentence has "
        "to change with it."
    )


def test_the_difference_is_documented():
    text = CLI_DOC.read_text(encoding="utf-8")

    assert "do not use this table" in text, (
        "docs/CLI.md no longer explains that the preview commands use their "
        "own exit codes. A reader scripting against the table will handle a "
        "missing file as `2` and never see it from --plan."
    )
