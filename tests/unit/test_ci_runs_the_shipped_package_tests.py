"""The distributions under `packages/` must have their tests run somewhere.

They ship: three Apache-2.0 distributions with entry points, documented in
FEATURES.md and GETTING_STARTED.md. They carry 91 tests between them, and
nothing executed any of them. The test job ran `tests/` only; the lint job
type-checks `packages/*/src/` without running anything. They were all green,
but nothing would have noticed if they stopped being.

`[dev]` already pulls scipy through `heldtospec[...,stats]`, so scikit-learn for
heldtospec-ml is the only dependency this added.

This asserts the arrangement rather than the outcome: a workflow that installs
the packages and a step that runs their tests. A test cannot verify what a
remote runner did, but it can fail when the step naming them is deleted.
"""

import pathlib

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github/workflows/ci.yml"
PACKAGES = REPO_ROOT / "packages"


def _test_job() -> dict:
    document = yaml.safe_load(WORKFLOW.read_text())
    return document["jobs"]["test"]


def test_there_are_shipped_packages_to_run():
    """Guard: an empty packages/ would make the assertions below vacuous."""
    shipped = [p for p in PACKAGES.iterdir() if (p / "pyproject.toml").is_file()]
    assert len(shipped) >= 3, shipped


@pytest.mark.parametrize(
    "package", ["heldtospec-llm", "heldtospec-ml", "heldtospec-stats"]
)
def test_each_package_is_installed_by_ci(package):
    steps = " ".join(str(step.get("run", "")) for step in _test_job()["steps"])

    assert f"packages/{package}" in steps, (
        f"{package} ships but ci.yml never installs it, so its tests cannot run"
    )


def test_a_step_runs_the_package_tests():
    runs = [str(step.get("run", "")) for step in _test_job()["steps"]]

    assert any("packages/*/tests" in run for run in runs), (
        "no step runs the shipped packages' tests"
    )


def test_the_documented_gate_covers_them_too():
    """CONTRIBUTING is what a contributor runs before opening a pull request."""
    text = (REPO_ROOT / "CONTRIBUTING.md").read_text()

    assert "pytest packages/*/tests" in text


@pytest.mark.parametrize(
    "package", ["heldtospec-llm", "heldtospec-ml", "heldtospec-stats"]
)
def test_each_package_actually_has_tests(package):
    """Guard: installing and running a package with no tests proves nothing."""
    found = list((PACKAGES / package / "tests").glob("test_*.py"))

    assert found, f"{package} is wired into CI but has no tests"
