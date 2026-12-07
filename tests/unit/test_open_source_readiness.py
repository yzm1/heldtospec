"""Regression checks for repository-owned open-source community metadata."""

import re
from pathlib import Path
from xml.etree import ElementTree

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
PUBLIC_GUIDES = {
    "docs/CHOOSING_HELDTOSPEC.md",
    "docs/MAINTENANCE.md",
    "docs/PRIVACY.md",
}
CATEGORY_LINE = "Open-source data quality gates for batch pipelines."
TAGLINE = "Define what good data looks like. Hold every run to it."
BRAND_ASSETS = {
    "docs/assets/brand/favicon.svg",
    "docs/assets/brand/heldtospec-asset-preview.svg",
    "docs/assets/brand/heldtospec-mark.svg",
    "docs/assets/brand/heldtospec-mark-dark.svg",
    "docs/assets/brand/heldtospec-mark-light.svg",
    "docs/assets/brand/heldtospec-mark-mono-dark.svg",
    "docs/assets/brand/heldtospec-mark-mono-light.svg",
    "docs/assets/brand/heldtospec-mark-small.svg",
    "docs/assets/brand/heldtospec-lockup.svg",
    "docs/assets/brand/heldtospec-lockup-reversed.svg",
    "docs/assets/brand/heldtospec-social-preview.svg",
}
MARK_SVG_ASSETS = {
    "docs/assets/brand/favicon.svg",
    "docs/assets/brand/heldtospec-mark.svg",
    "docs/assets/brand/heldtospec-mark-dark.svg",
    "docs/assets/brand/heldtospec-mark-light.svg",
    "docs/assets/brand/heldtospec-mark-mono-dark.svg",
    "docs/assets/brand/heldtospec-mark-mono-light.svg",
    "docs/assets/brand/heldtospec-mark-small.svg",
}
RASTER_BRAND_ASSETS = {
    "docs/assets/brand/favicon-16x16.png": (16, 16),
    "docs/assets/brand/favicon-32x32.png": (32, 32),
    "docs/assets/brand/favicon-48x48.png": (48, 48),
    "docs/assets/brand/heldtospec-asset-preview.png": (1280, 900),
    "docs/assets/brand/heldtospec-mark-64.png": (64, 64),
    "docs/assets/brand/heldtospec-mark-128.png": (128, 128),
    "docs/assets/brand/heldtospec-mark-256.png": (256, 256),
    "docs/assets/brand/heldtospec-mark-512.png": (512, 512),
    "docs/assets/brand/heldtospec-mark-1024.png": (1024, 1024),
    "docs/assets/brand/heldtospec-social-preview.png": (1280, 640),
}


def _pyproject() -> dict:
    return tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_required_community_files_are_present_and_linked():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    for relative in COMMUNITY_FILES:
        assert (REPO_ROOT / relative).is_file(), f"missing {relative}"
        # README is also the PyPI long description, where relative links
        # break, so it links the GitHub copy.
        link = f"](https://github.com/yzm1/heldtospec/blob/main/{relative})"
        assert link in readme, f"README.md does not link to {relative}"


def test_citation_matches_package_identity():
    project = _pyproject()["project"]
    citation = yaml.safe_load((REPO_ROOT / "CITATION.cff").read_text(encoding="utf-8"))

    assert citation["cff-version"] == "1.2.0"
    assert citation["title"] == "HeldToSpec"
    assert citation["version"] == project["version"]
    assert citation["license"] == project["license"]
    assert citation["repository-code"] == project["urls"]["Repository"]


def test_public_project_metadata_names_maintainer_and_help_urls():
    project = _pyproject()["project"]

    assert project["maintainers"]
    assert project["description"] == CATEGORY_LINE
    assert {"Changelog", "Documentation", "Issues", "Repository"} <= set(
        project["urls"]
    )


def test_positioning_is_consistent_across_public_entry_points():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    docs_home = (REPO_ROOT / "docs" / "index.md").read_text(encoding="utf-8")
    mkdocs = yaml.load(
        (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    repository_metadata = (REPO_ROOT / ".github" / "REPOSITORY_METADATA.md").read_text(
        encoding="utf-8"
    )

    for text in (readme, docs_home, repository_metadata):
        assert CATEGORY_LINE in text
        assert TAGLINE in text

    assert mkdocs["site_description"] == CATEGORY_LINE

    for text in (readme, docs_home, repository_metadata):
        normalized = text.lower()
        assert "local-first" in normalized
        assert "hosted" in normalized
        assert "command-line" in normalized
        assert "python" in normalized

    normalized_readme = " ".join(readme.split())
    assert "does not need to be written in Python" in normalized_readme


def test_process_integration_is_not_positioned_as_python_only():
    scripts = _pyproject()["project"]["scripts"]
    assert scripts["heldtospec"] == "heldtospec.__main__:main"

    integration_guides = (
        "docs/CHOOSING_HELDTOSPEC.md",
        "docs/CLI.md",
        "docs/DEPLOYMENT.md",
        "docs/GETTING_STARTED.md",
        "docs/ORCHESTRATORS.md",
    )

    for relative in integration_guides:
        text = (REPO_ROOT / relative).read_text(encoding="utf-8")
        assert "heldtospec.exe" in text, f"{relative} omits the Windows command"

    choosing = (REPO_ROOT / "docs/CHOOSING_HELDTOSPEC.md").read_text(encoding="utf-8")
    normalized_choosing = " ".join(choosing.split())
    assert "runs in your Python environment" not in normalized_choosing
    assert (
        "calling pipeline does not need to be written in Python" in normalized_choosing
    )


def test_brand_assets_are_valid_published_svg_files():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    mkdocs = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")
    manifest = (REPO_ROOT / "MANIFEST.in").read_text(encoding="utf-8")

    for relative in BRAND_ASSETS:
        path = REPO_ROOT / relative
        assert path.is_file(), f"missing {relative}"
        root = ElementTree.parse(path).getroot()
        assert root.tag.endswith("svg")
        assert root.attrib.get("viewBox"), f"{relative} has no viewBox"
        assert root.find("{http://www.w3.org/2000/svg}title") is not None

    assert "docs/assets/brand/heldtospec-mark.svg" in readme
    assert "assets/brand/heldtospec-mark.svg" in mkdocs
    assert "favicon: assets/brand/favicon.svg" in mkdocs
    assert "recursive-include docs *.md *.txt *.html *.svg *.png *.json" in manifest
    assert "BRAND.md" in mkdocs


def test_mark_masters_use_portable_vector_primitives():
    forbidden_elements = {"filter", "image", "linearGradient", "radialGradient"}

    for relative in MARK_SVG_ASSETS:
        root = ElementTree.parse(REPO_ROOT / relative).getroot()
        element_names = {element.tag.rsplit("}", 1)[-1] for element in root.iter()}
        assert not element_names & forbidden_elements, (
            f"{relative} contains effects or embedded images that reduce portability"
        )


def test_superseded_mark_is_archived_outside_the_published_asset_family():
    legacy_mark = REPO_ROOT / "docs/assets/brand/legacy/heldtospec-mark-v1.svg"

    assert legacy_mark.is_file()
    assert legacy_mark.relative_to(REPO_ROOT).as_posix() not in BRAND_ASSETS


def test_raster_brand_assets_are_upload_ready_png_files():
    for relative, expected_dimensions in RASTER_BRAND_ASSETS.items():
        payload = (REPO_ROOT / relative).read_bytes()
        assert payload[:8] == b"\x89PNG\r\n\x1a\n", f"{relative} is not a PNG"
        dimensions = tuple(
            int.from_bytes(payload[offset : offset + 4], "big") for offset in (16, 20)
        )
        assert dimensions == expected_dimensions


def test_source_manifest_includes_community_files():
    manifest = (REPO_ROOT / "MANIFEST.in").read_text(encoding="utf-8")

    for relative in COMMUNITY_FILES:
        assert f"include {relative}" in manifest


def test_release_readiness_tracks_every_pinned_tool_profile():
    checker = (REPO_ROOT / "tools" / "verify_release_readiness.py").read_text(
        encoding="utf-8"
    )

    for relative in (
        "requirements/ci-tools.txt",
        "requirements/quality-tools.txt",
        "requirements/release-tools.txt",
    ):
        assert (REPO_ROOT / relative).is_file(), f"missing {relative}"
        assert f'"{relative}"' in checker


def test_issue_entry_points_route_support_and_security_safely():
    config = yaml.safe_load(
        (REPO_ROOT / ".github/ISSUE_TEMPLATE/config.yml").read_text(encoding="utf-8")
    )

    assert config["blank_issues_enabled"] is False
    contact_urls = {link["url"] for link in config["contact_links"]}
    assert "https://github.com/yzm1/heldtospec/security/policy" in contact_urls
    assert "https://github.com/yzm1/heldtospec/blob/main/SUPPORT.md" in contact_urls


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


def test_scope_privacy_and_maintenance_guides_are_publicly_linked():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    mkdocs = (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8")

    for relative in PUBLIC_GUIDES:
        assert (REPO_ROOT / relative).is_file(), f"missing {relative}"
        link = f"](https://yzm1.github.io/heldtospec/{Path(relative).stem}/)"
        assert link in readme, f"README.md does not link to {relative}"
        assert Path(relative).name in mkdocs, f"mkdocs.yml does not publish {relative}"

    assert "lightning-fast" not in readme.lower()
    assert "](https://github.com/yzm1/heldtospec/releases)" in readme


def test_package_readme_links_and_images_work_outside_the_repository():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    targets = re.findall(r'\]\(([^)]+)\)|(?:href|src)="([^"]+)"', readme)
    assert targets
    assert all((markdown or html).startswith("https://") for markdown, html in targets)


def test_documentation_config_has_canonical_public_url_and_no_tracking():
    mkdocs = yaml.load(
        (REPO_ROOT / "mkdocs.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )

    assert mkdocs["site_url"] == "https://yzm1.github.io/heldtospec/"
    assert "analytics" not in mkdocs["extra"]
    assert mkdocs["theme"]["font"] == "false"

    project = _pyproject()["project"]
    assert project["urls"]["Documentation"] == mkdocs["site_url"]


def test_notice_distinguishes_original_work_from_separate_dependencies():
    notice = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")

    assert "2025-2026" in notice
    assert "synthetic sample data" in notice
    assert "Third-party dependencies are distributed separately" in notice
    assert "bundles third-party" not in notice


def test_example_run_outputs_are_ignored_instead_of_committed():
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    run_directory = REPO_ROOT / "examples" / "data" / "runs"

    assert "examples/data/runs/" in gitignore
    assert not list(run_directory.glob("*"))


def test_secret_scan_exceptions_are_exact_reviewed_fingerprints():
    ignore_file = REPO_ROOT / ".gitleaksignore"
    entries = {
        line
        for line in ignore_file.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    }

    assert entries == {
        "468ead6d232013acb97c60e5598b2b3a5317a9ee:tests/unit/test_redaction.py:generic-api-key:23",
        "553e5aace6af8db25e220f080adf4c9d14ca8106:docs/AUDIT_BY_FILE.md:generic-api-key:852",
        "553e5aace6af8db25e220f080adf4c9d14ca8106:docs/AUDIT_BY_FILE.md:generic-api-key:853",
        "553e5aace6af8db25e220f080adf4c9d14ca8106:tests/unit/test_credential_masking.py:generic-api-key:21",
        "3dd23d6d244342d9bfb9068bc5598f0e61f129b0:examples/custom_providers/vault.py:generic-api-key:210",
        "e2f26e17203d5e566f4c0c601687cfa7d92adf0d:tests/unit/test_redaction.py:generic-api-key:40",
        "089c04faa5514b6d5575f18335a93a8ddb0ecde9:docs/plans/PLAN_log_redaction.md:generic-api-key:75",
        # The fake password in the subcommand redaction test, before its
        # value was made low-entropy.
        "8cb2785fb6f0e6daa005771433f8e272c444e9b1:tests/unit/cli/test_subcommand_errors_do_not_print_credentials.py:generic-api-key:23",
        # Historical mutation baseline digests verified against source blobs.
        "28d7f19c639bf28fccd90b9d5d1cbdf200a5d86c:mutation-baseline.json:generic-api-key:415",
        "28d7f19c639bf28fccd90b9d5d1cbdf200a5d86c:mutation-baseline.json:generic-api-key:454",
        "28d7f19c639bf28fccd90b9d5d1cbdf200a5d86c:mutation-baseline.json:generic-api-key:493",
        "28d7f19c639bf28fccd90b9d5d1cbdf200a5d86c:mutation-baseline.json:generic-api-key:532",
        "28d7f19c639bf28fccd90b9d5d1cbdf200a5d86c:mutation-baseline.json:generic-api-key:571",
        "28d7f19c639bf28fccd90b9d5d1cbdf200a5d86c:mutation-baseline.json:generic-api-key:616",
        "cf96cc6eceb385cbe7ceb3686822f62efb5c484f:mutation-baseline.json:generic-api-key:21",
        "cf96cc6eceb385cbe7ceb3686822f62efb5c484f:mutation-baseline.json:generic-api-key:64",
        "cf96cc6eceb385cbe7ceb3686822f62efb5c484f:mutation-baseline.json:generic-api-key:148",
        "cf96cc6eceb385cbe7ceb3686822f62efb5c484f:mutation-baseline.json:generic-api-key:170",
        "f9745be01d70343d69076c8428ca986f1a86a87d:mutation-baseline.json:generic-api-key:55",
        "2383da8cd3b04b42893f850df6778f05d613cd01:mutation-baseline.json:generic-api-key:4",
        "2383da8cd3b04b42893f850df6778f05d613cd01:mutation-baseline.json:generic-api-key:5",
        "2383da8cd3b04b42893f850df6778f05d613cd01:mutation-baseline.json:generic-api-key:7",
    }
