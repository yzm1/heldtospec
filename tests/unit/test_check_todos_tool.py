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


class TestItSaysWhenItCouldNotLook:
    """A checker that cannot tell "found nothing" from "could not look"
    reports a clean tree when it failed to read one.

    This tool already applied that principle in one place: the `git ls-files`
    branch prints to stderr and returns nonzero, with a comment saying "say so
    rather than reporting a clean tree we never looked at". Two other skip
    paths did not -- a file that cannot be decoded, and a named file that does
    not exist -- and both exited 0 in silence.

    Found by the audit `docs/OBLIGATION_SURVEY.md` asks for under **V2**:
    call each shipping checker on an input it cannot parse and see whether the
    result is distinguishable from a clean tree. It was not.

    The two are treated differently on purpose. Undecodable bytes are not
    source text, so skipping them is right and the scan still did its job --
    it is reported and does not fail. A *named* file that is not there is a
    caller asking for something to be checked that was not, so that fails.
    """

    def test_an_undecodable_file_is_reported_rather_than_skipped(self, tmp_path):
        target = tmp_path / "not_text.py"
        target.write_bytes(b"\xff\xfe invalid \xc3\x28")

        result = _run(str(target))

        assert "not UTF-8" in result.stderr
        assert str(target) in result.stderr

    def test_but_it_does_not_fail_the_run(self, tmp_path):
        """It is not source, so the scan's verdict over real source stands."""
        target = tmp_path / "not_text.py"
        target.write_bytes(b"\xff\xfe invalid \xc3\x28")

        assert _run(str(target)).returncode == 0

    def test_a_named_file_that_is_absent_fails(self, tmp_path):
        """The caller asked for it and it was not checked. Answering 0 would
        report success about a file nobody read."""
        result = _run(str(tmp_path / "gone.py"))

        assert result.returncode == 1
        assert "do not exist" in result.stderr

    def test_a_clean_named_file_still_passes(self, tmp_path):
        """Non-vacuity: the two reports above must not have made everything
        fail."""
        target = tmp_path / "clean.py"
        target.write_text("x = 1\n", encoding="utf-8")

        result = _run(str(target))

        assert result.returncode == 0
        assert result.stderr.strip() == ""

    def test_a_real_todo_is_still_the_thing_that_fails(self, tmp_path):
        """The tool's actual job, unchanged by any of the above."""
        target = tmp_path / "has_todo.py"
        target.write_text("# TODO: later\n", encoding="utf-8")

        result = _run(str(target))

        assert result.returncode == 1
        assert "TODO" in result.stderr

    def test_the_three_outcomes_read_differently(self, tmp_path):
        """A reader has to know which happened: a finding, an unreadable
        file, and a missing one need three different responses."""
        todo = tmp_path / "a.py"
        todo.write_text("# TODO: x\n", encoding="utf-8")
        binary = tmp_path / "b.py"
        binary.write_bytes(b"\xff\xfe\x00")

        messages = {
            _run(str(todo)).stderr.strip(),
            _run(str(binary)).stderr.strip(),
            _run(str(tmp_path / "c.py")).stderr.strip(),
        }

        assert len(messages) == 3, messages
