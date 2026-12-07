"""A failed contract verification must name the column and the rule.

The panel said only:

    ╭─ Contract Verification Failed ─╮
    │ ✗ Data failed contract verification │

A contract exists to say *what changed*. Being told that something did,
without which column or which rule, is close to useless on a wide table -- the
next step was to re-run at a lower log level and read Polars expression errors
out of the noise.

The information was there the whole time. `run_pipeline` returns a
`ValidationResult` carrying the violations, and this branch discarded it.

A *removed* column already produced a good message, because that failure is
raised as a config error before the pipeline starts. The two most common
drifts -- a constraint breached, and a column whose type changed -- both
reached this panel and said nothing.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from heldtospec.errors import ExitCode
from tests.conftest import isolated_env

BASELINE = "id,name,amount\n1,alice,10.5\n2,bob,20.5\n"


@pytest.fixture
def contract(tmp_path):
    (tmp_path / "v1.csv").write_text(BASELINE)
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "contract",
            "init",
            "v1.csv",
            "-o",
            "c.yaml",
        ],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        timeout=300,
    )
    assert completed.returncode == 0, completed.stderr
    return tmp_path


def _verify(workspace, csv: str):
    (workspace / "v2.csv").write_text(csv)
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", "contract", "verify", "c.yaml", "v2.csv"],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=300,
    )


def test_unchanged_data_still_passes(contract):
    completed = _verify(contract, BASELINE)
    assert completed.returncode == ExitCode.SUCCESS, completed.stdout


def test_a_breached_constraint_names_the_column_and_the_rule(contract):
    completed = _verify(contract, "id,name,amount\n1,,10.5\n2,bob,20.5\n")

    assert completed.returncode == ExitCode.THRESHOLD_VIOLATION
    output = completed.stdout + completed.stderr
    assert "name" in output, output
    assert "column_null_percentage" in output, output
    assert "50.0" in output, "the measured value is what makes it actionable"


def test_a_duplicate_in_a_unique_column_is_named(contract):
    completed = _verify(contract, "id,name,amount\n1,alice,10.5\n1,bob,20.5\n")

    output = completed.stdout + completed.stderr
    assert "id" in output
    assert "uniqueness" in output, output


def test_a_changed_type_says_which_check_could_not_run(contract):
    """A type change breaches no threshold: the constraint built for the old
    type cannot be evaluated at all, so it arrives as an error record rather
    than a violation, and needs its own line."""
    completed = _verify(contract, "id,name,amount\nA,alice,10.5\nB,bob,20.5\n")

    output = completed.stdout + completed.stderr
    assert "id" in output, output
    assert "could not run" in output, output


def test_the_polars_expression_dump_is_not_shown(contract):
    """Polars appends the failing expression and the one it was nested in --
    four lines of internals in a panel that exists to name a column."""
    completed = _verify(contract, "id,name,amount\nA,alice,10.5\nB,bob,20.5\n")

    output = completed.stdout + completed.stderr
    assert "dyn float" not in output, output
    assert "larger expression" not in output, output


def test_the_synthetic_task_marker_is_not_listed(contract):
    """`TASK_EXECUTION_ERROR` restates the count of the errors beside it."""
    completed = _verify(contract, "id,name,amount\nA,alice,10.5\nB,bob,20.5\n")

    assert "TASK_EXECUTION_ERROR" not in completed.stdout, completed.stdout


def test_a_removed_column_keeps_its_existing_message(contract):
    """This one was already good and must stay that way."""
    completed = _verify(contract, "id,name\n1,alice\n2,bob\n")

    output = completed.stdout + completed.stderr
    assert "amount" in output, output
    assert "matches no resolved column" in output, output
