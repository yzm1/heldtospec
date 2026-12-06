"""The documentation must reach somewhere a reader can open it.

`mkdocs build --strict` ran on every push and the result was discarded: no
`gh-deploy`, no Pages step, nothing that published it. The site existed and
nobody could read it, which for a project about to be public is the same as
not having documentation.

`.github/workflows/docs.yml` publishes it to `gh-pages`. The GitHub Pages
deployment actions would be the more modern route; they are not used because
pinning them needs commit SHAs that cannot be verified from this checkout, and
`test_every_external_action_is_pinned_to_an_immutable_commit` rightly refuses
a tag. `gh-deploy` needs only actions already pinned here.

These tests check the arrangement, which is all a test can do about a remote
runner: a workflow exists, it triggers on main, it builds strictly before
publishing, and the write permission it needs is scoped to the one job that
needs it.
"""

import pathlib

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github/workflows/docs.yml"


@pytest.fixture(scope="module")
def workflow() -> dict:
    assert WORKFLOW.is_file(), "no docs workflow -- the site is built and discarded"
    return yaml.safe_load(WORKFLOW.read_text())


def test_it_runs_on_pushes_to_main(workflow):
    # PyYAML reads a bare `on:` key as the boolean True.
    triggers = workflow.get("on") or workflow.get(True)
    assert "main" in triggers["push"]["branches"]


def test_it_builds_strictly_before_publishing(workflow):
    """A warning that --strict turns into an error must not be published."""
    runs = [str(step.get("run", "")) for step in workflow["jobs"]["publish"]["steps"]]

    assert any("mkdocs build --strict" in run for run in runs)
    assert any("gh-deploy" in run for run in runs)

    strict_at = next(i for i, r in enumerate(runs) if "mkdocs build --strict" in r)
    deploy_at = next(i for i, r in enumerate(runs) if "gh-deploy" in r)
    assert strict_at < deploy_at, "publishing before the strict build proves nothing"


def test_write_permission_is_scoped_to_the_publishing_job(workflow):
    """The workflow default stays read-only; only the job that writes may."""
    assert workflow["permissions"] == {"contents": "read"}
    assert workflow["jobs"]["publish"]["permissions"] == {"contents": "write"}


def test_the_docs_extra_can_build_the_site():
    """gh-deploy is part of mkdocs, but the extra must actually install it."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        extras = tomllib.load(handle)["project"]["optional-dependencies"]

    assert any("mkdocs" in dep for dep in extras["docs"])


def test_the_roadmap_entry_matches_reality():
    """This file and docs/ROADMAP.md must not disagree about whether it ships."""
    roadmap = (REPO_ROOT / "docs/ROADMAP.md").read_text()
    line = next(
        line for line in roadmap.splitlines() if "Publish the docs site" in line
    )

    assert "**Open.**" not in line, (
        "the docs workflow exists but ROADMAP still calls publishing open"
    )
