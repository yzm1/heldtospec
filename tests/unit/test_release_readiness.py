"""Tests for the release-readiness gate used before publishing."""

import importlib.util
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
TOOL = REPO_ROOT / "tools" / "verify_release_readiness.py"

spec = importlib.util.spec_from_file_location("verify_release_readiness", TOOL)
assert spec and spec.loader
readiness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(readiness)


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *arguments],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )


def test_current_candidate_inputs_are_consistent():
    result = _run("--allow-dirty")
    assert result.returncode == 0, result.stderr


def test_release_tag_must_match_the_project_version():
    result = _run("--allow-dirty", "--tag", "v999.0.0")
    assert result.returncode == 1
    assert "does not match project version" in result.stderr


def test_candidate_requires_unreleased_notes_to_be_promoted():
    result = _run("--allow-dirty", "--candidate")
    assert result.returncode == 1
    assert "still has Unreleased entries" in result.stderr


def test_tool_profiles_are_exactly_pinned():
    assert not readiness._profile_failures(REPO_ROOT)


def test_boundary_uses_the_current_immutable_contract():
    assert not readiness._boundary_failures(REPO_ROOT)


def test_project_version_comes_from_the_project_table():
    assert readiness._project_version(REPO_ROOT) == "0.3.0"


def _root(tmp_path: Path, *, version: str, changelog: str) -> Path:
    (tmp_path / "pyproject.toml").write_text(
        f'[project]\nname = "heldtospec"\nversion = "{version}"\n', encoding="utf-8"
    )
    (tmp_path / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    return tmp_path


def test_a_dated_section_is_told_to_bump_rather_than_to_promote(tmp_path):
    """Promoting into a closed section would misfile the work.

    A version whose section already carries a date has shipped: its entries
    describe that release. Telling the releaser to move pending work into it
    produces a changelog where a dated release claims changes made after it.
    The version is what is stale, so that is what the message names.
    """
    root = _root(
        tmp_path,
        version="0.3.0",
        changelog="## [Unreleased]\n\n### Added\n\n- A pending change.\n\n"
        "## [0.3.0] - 2026-01-10\n\n### Added\n\n- A shipped change.\n",
    )

    failures = readiness._identity_failures(root, None, candidate=True)

    assert any("bump [project].version" in failure for failure in failures)
    assert not any("move them into" in failure for failure in failures)


def test_an_undated_section_is_told_to_promote(tmp_path):
    """The section exists and has not shipped, so the entries belong in it."""
    root = _root(
        tmp_path,
        version="0.4.0",
        changelog="## [Unreleased]\n\n### Added\n\n- A pending change.\n\n"
        "## [0.4.0]\n\n### Added\n\n- Already promoted.\n",
    )

    failures = readiness._identity_failures(root, None, candidate=True)

    assert any("move them into the 0.4.0 release section" in f for f in failures)
    assert not any("bump [project].version" in failure for failure in failures)
