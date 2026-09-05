"""Two mutation runs at once must not delete each other's worker trees.

`tools/mutate.py` gives each worker a copy of the tree from HEAD, and
`_make_worktrees` begins by deleting whatever already sits at `w0..wN`. With a
fixed scratch directory -- the default was `/tmp/heldtospec-mutate` -- a second
run therefore deletes the first run's trees while its workers are reading them,
and copies over the top.

The visible symptom is the "not in HEAD" refusal firing on paths that are
plainly in HEAD, which is how this was found: a second measurement was started
while the first was still going.

The invisible symptom is the one that matters, and it is the exact hazard that
refusal was written to prevent. A worker reading a tree that is momentarily
missing files fails to *collect*, pytest exits nonzero, and nonzero is
indistinguishable from a killed mutant -- so the run reports a score it never
measured. A mutation score is the exit criterion in
`docs/TESTING_STRATEGY.md`; an instrument that can silently report a number it
did not measure is worse than no instrument.

Measuring several modules at once is the obvious thing to do, so it must not
be the dangerous thing to do. Each run now builds its trees somewhere unique
and removes them afterwards, and an explicitly passed `--scratch` is still
honoured exactly -- somebody who names a path wants to look at what is in it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "tools" / "mutate.py"

#: The path the driver used to hard-code. Named here so that reintroducing it
#: fails, rather than quietly restoring the collision.
FORMER_FIXED_SCRATCH = "/tmp/heldtospec-mutate"


def test_the_driver_is_where_the_documentation_says():
    """Guard: every assertion below reads this file."""
    assert TOOL.is_file()


def test_no_fixed_scratch_path_is_baked_in():
    source = TOOL.read_text(encoding="utf-8")

    assert f'default="{FORMER_FIXED_SCRATCH}"' not in source, (
        "a fixed default scratch directory makes two concurrent runs delete "
        "each other's worker trees"
    )


def test_the_scratch_default_is_unique_per_run():
    """`tempfile.mkdtemp` is what makes it unique; assert the mechanism, since
    "unique" cannot be observed from one process."""
    source = TOOL.read_text(encoding="utf-8")

    assert "tempfile.mkdtemp" in source


def test_an_explicit_scratch_is_still_honoured(tmp_path):
    """Somebody who names a path wants to inspect what lands in it, so that
    path must be used and left behind."""
    target = "src/heldtospec/metrics/validity/sets.py"
    scratch = tmp_path / "keep-me"

    result = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            target,
            "tests/unit/test_check_todos_tool.py",
            "--scratch",
            str(scratch),
            "--workers",
            "1",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )

    assert result.returncode == 0, result.stderr
    assert (scratch / "w0").is_dir(), "the named directory was not used"


def test_a_run_with_no_scratch_named_leaves_nothing_behind(tmp_path):
    """The default is temporary, so a long session does not accumulate copies
    of the whole tree."""
    before = set(Path("/tmp").glob("heldtospec-mutate-*"))

    result = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "src/heldtospec/metrics/validity/sets.py",
            "tests/unit/test_check_todos_tool.py",
            "--workers",
            "1",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )

    assert result.returncode == 0, result.stderr
    assert set(Path("/tmp").glob("heldtospec-mutate-*")) == before


@pytest.mark.parametrize(
    "argument", ["target", "tests"], ids=["missing tests", "missing both"]
)
def test_the_driver_refuses_an_incomplete_invocation(argument: str):
    """Non-vacuity for the runs above: the driver has real arguments and
    would not exit 0 by simply doing nothing."""
    argv = [sys.executable, str(TOOL)]
    if argument == "tests":
        argv.append("src/heldtospec/metrics/validity/sets.py")

    result = subprocess.run(argv, cwd=REPO_ROOT, capture_output=True, text=True)

    assert result.returncode != 0


def test_a_test_path_that_is_not_in_head_is_still_refused(tmp_path):
    """The refusal this collision was masquerading as. It exists because a
    path present only on disk is absent from every worker copy, so pytest
    fails to collect and every mutant looks killed.
    """
    result = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "src/heldtospec/metrics/validity/sets.py",
            "tests/unit/a_file_that_is_not_committed.py",
            "--workers",
            "1",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )

    assert result.returncode == 2
    assert "not in HEAD" in result.stderr
