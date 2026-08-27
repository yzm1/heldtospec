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


def test_issue_entry_points_route_support_and_security_safely():
    config = yaml.safe_load(
        (REPO_ROOT / ".github/ISSUE_TEMPLATE/config.yml").read_text(encoding="utf-8")
    )

    assert config["blank_issues_enabled"] is False
    contact_urls = {link["url"] for link in config["contact_links"]}
    assert "https://github.com/yzm1/quivra/security/policy" in contact_urls
    assert "https://github.com/yzm1/quivra/blob/main/SUPPORT.md" in contact_urls


def test_issue_forms_are_parseable_and_require_conduct_acknowledgement():
    template_root = REPO_ROOT / ".github/ISSUE_TEMPLATE"
    forms = sorted(template_root.glob("*.yml"))

    assert {path.name for path in forms} == {
        "bug_report.yml",
        "config.yml",
        "feature_request.yml",
        "question.yml",
    }
    for path in forms:
        if path.name == "config.yml":
            continue
        form = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert {"name", "description", "body"} <= set(form)
        ids = [item["id"] for item in form["body"] if "id" in item]
        assert len(ids) == len(set(ids)), f"duplicate field ID in {path.name}"
        assert "conduct" in ids


def test_sensitive_repository_files_have_an_owner():
    codeowners = (REPO_ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8")

    assert "* @yzm1" in codeowners
    assert "/.github/ @yzm1" in codeowners
    assert "/SECURITY.md @yzm1" in codeowners
