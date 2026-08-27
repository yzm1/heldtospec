"""Regression checks for repository-owned open-source community metadata."""

from pathlib import Path

import yaml

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10
    import tomli as tomllib


REPO_ROOT = Path(__file__).resolve().parents[2]
COMMUNITY_FILES = {
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    "GOVERNANCE.md",
    "SECURITY.md",
    "SUPPORT.md",
    "CITATION.cff",
}


def _pyproject() -> dict:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_required_community_files_are_present_and_linked():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    for relative in COMMUNITY_FILES:
        assert (REPO_ROOT / relative).is_file(), f"missing {relative}"
        assert f"]({relative})" in readme, f"README.md does not link to {relative}"


def test_citation_matches_package_identity():
    project = _pyproject()["project"]
    citation = yaml.safe_load((REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8"))

    assert citation["cff-version"] == "1.2.0"
    assert citation["title"] == "Quivra"
    assert citation["version"] == project["version"]
    assert citation["license"] == project["license"]
    assert citation["repository-code"] == project["urls"]["Repository"]


def test_public_project_metadata_names_maintainer_and_help_urls():
    project = _pyproject()["project"]

    assert project["maintainers"]
    assert {"Changelog", "Documentation", "Issues", "Repository"} <= set(
        project["urls"]
    )


def test_source_manifest_includes_community_files():
    manifest = (REPO_ROOT / "MANIFEST.in").read_text(encoding="utf-8")

    for relative in COMMUNITY_FILES:
        assert f"include {relative}" in manifest
