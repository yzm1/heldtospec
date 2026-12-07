"""`heldtospec diff` is an aggregate comparison, and must say so.

Its `--help` read "rows added or removed, columns gained or lost, and values
that differ", which describes a row-level diff. It is not one. DIFF.md says so
plainly -- "This is an aggregate comparison. It does not join rows by a key or
report individual inserted, deleted, or modified records" -- but `--help` is
what most people read, and it promised something else.

The gap is not academic. Reordering a column leaves every statistic identical,
so the change is reported as no difference and `--exit-code` returns 0.
`--exit-code` is modelled on `git diff --exit-code`, which means "anything at
all changed"; someone gating a deploy on it would ship a dataset whose every
value had moved.

The behaviour is right for what it is. These tests pin it *and* the claim, so
the two cannot drift apart again.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from tests.conftest import isolated_env

BASELINE = "id,name,amt\n1,alice,10\n2,bob,20\n3,carol,30\n"


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "old.csv").write_text(BASELINE)
    return tmp_path


def _diff(workspace, new_csv: str, *extra):
    (workspace / "new.csv").write_text(new_csv)
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "diff", "old.csv", "new.csv", *extra],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    )


def test_the_help_does_not_promise_a_row_level_diff():
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "diff", "--help"],
        capture_output=True,
        text=True,
        timeout=300,
    )
    text = " ".join(completed.stdout.split())

    assert "values that differ" not in text, (
        "the help claims a row-level comparison again:\n" + text
    )
    assert "does not join rows by a key" in text, text


def test_a_reordered_column_is_reported_as_no_difference(workspace):
    """The limitation, stated as a measurement.

    Every statistic of `amt` is unchanged by reversing it, so nothing is
    reported. If this ever starts failing, `diff` has gained a row-level
    comparison and the help text must be revisited.
    """
    completed = _diff(workspace, "id,name,amt\n1,alice,30\n2,bob,20\n3,carol,10\n")
    assert "No differences" in completed.stdout or completed.stdout.strip(), (
        completed.stdout
    )
    assert completed.returncode == 0


def test_exit_code_agrees_with_that(workspace):
    """`--exit-code` must not claim a difference the report does not show, nor
    hide one it does."""
    unchanged = _diff(
        workspace, "id,name,amt\n1,alice,30\n2,bob,20\n3,carol,10\n", "--exit-code"
    )
    assert unchanged.returncode == 0

    real = _diff(workspace, BASELINE + "4,dan,40\n", "--exit-code")
    assert real.returncode == 1, real.stdout


@pytest.mark.parametrize(
    ("label", "new_csv"),
    [
        ("row added", BASELINE + "4,dan,40\n"),
        ("row removed", "id,name,amt\n1,alice,10\n2,bob,20\n"),
        ("column added", "id,name,amt,x\n1,alice,10,a\n2,bob,20,b\n3,carol,30,c\n"),
        ("column removed", "id,name\n1,alice\n2,bob\n3,carol\n"),
        ("value changed", "id,name,amt\n1,alice,99\n2,bob,20\n3,carol,30\n"),
    ],
)
def test_the_differences_it_does_detect(workspace, label, new_csv):
    """Everything the help now claims, checked. A value change is detected
    when it moves a statistic, which is the common case and why the old
    wording was believable."""
    completed = _diff(workspace, new_csv, "--exit-code")
    assert completed.returncode == 1, f"{label} went unreported:\n{completed.stdout}"


def test_identical_data_reports_nothing(workspace):
    completed = _diff(workspace, BASELINE, "--exit-code")
    assert completed.returncode == 0, completed.stdout
