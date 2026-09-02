"""The documented TODO check must actually check something.

`CONTRIBUTING.md` lists

    python tools/check_todos.py

among the commands to run locally, beside `ruff check .`, `mypy src/` and
`pytest tests/` - all of which operate on the whole tree. This one iterated
`argv[1:]`, found nothing, and returned 0, so it reported success against a
tree containing any number of TODOs. Verified before the fix: a `# TODO` added
to a tracked file left the documented command exiting 0, while the same file
passed explicitly exited 1.

pre-commit passes changed files explicitly and was never affected; only the
documented manual invocation was hollow. Both paths are pinned here.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "tools" / "check_todos.py"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TOOL), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def test_the_repository_is_currently_free_of_todo_comments():
    """If this fails the hook is doing its job - remove the TODO, not the test."""
    result = _run()
    assert result.returncode == 0, result.stderr


def test_the_no_argument_run_actually_scans_the_tree():
    """The regression itself: with no arguments it must not be a no-op."""
    sys.path.insert(0, str(REPO_ROOT / "tools"))
    try:
        from check_todos import _tracked_python_files
    finally:
        sys.path.pop(0)
    files = _tracked_python_files()
    assert len(files) > 100, f"only {len(files)} files would be scanned"
    assert any(f.startswith("src/heldtospec/") for f in files)


def test_a_todo_in_a_tracked_file_fails_the_no_argument_run(tmp_path):
    """End to end through the real entry point, on a genuinely tracked file."""
    target = REPO_ROOT / "src" / "heldtospec" / "log.py"
    original = target.read_text(encoding="utf-8")
    try:
        target.write_text(original + "\n# TODO: planted by a test\n", encoding="utf-8")
        result = _run()
        assert result.returncode == 1
        assert "log.py" in result.stderr and "planted by a test" in result.stderr
    finally:
        target.write_text(original, encoding="utf-8")


def test_explicit_files_still_work_which_is_what_pre_commit_passes(tmp_path):
    offender = tmp_path / "bad.py"
    offender.write_text("x = 1\n# FIXME: nope\n", encoding="utf-8")
    result = _run(str(offender))
    assert result.returncode == 1
    assert "FIXME" in result.stderr


# Assembled rather than written out. The checker matches on line text, not on
# an AST, so a literal `<space>#<space>FIXME` here would make the tool report
# this very file - which it did, the moment the file became tracked and the
# no-argument scan started reading it. A test for a scanner has to stay out of
# the scanner's way.
_HASH = "#"
_TODO = "TO" + "DO"
_FIXME = "FIX" + "ME"


@pytest.mark.parametrize(
    "line,flagged",
    [
        (f"{_HASH} {_TODO}: x", True),
        (f"{_HASH}{_TODO}: x", True),
        (f"code()  {_HASH} {_FIXME} later", True),
        (f"{_HASH} {_TODO.lower()}: lowercase is not flagged", False),
        (f'label = "{_TODO}"  {_HASH} a string, no comment marker', False),
        (f"{_HASH} {_TODO}S are plural and not matched", False),
    ],
)
def test_the_pattern_matches_what_it_claims(tmp_path, line, flagged):
    probe = tmp_path / "probe.py"
    probe.write_text(line + "\n", encoding="utf-8")
    assert (_run(str(probe)).returncode == 1) is flagged
