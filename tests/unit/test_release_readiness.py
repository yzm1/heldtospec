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
