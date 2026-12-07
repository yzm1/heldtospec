"""The workflows cannot quietly start billing more runner minutes.

A private repository pays for every hosted-runner minute. Three shapes of
workflow have run up that bill before, here and in a sibling project:

- a schedule that keeps firing on an unchanged commit (the nightly failed 101
  nights running on one commit, billing every job each time);
- a job with no timeout, which may run for GitHub's six-hour maximum;
- a fan-out on every pull request: a big matrix, Windows (2x) and macOS (10x)
  runners, or workflows chained through `workflow_run`.

Each rule below is one of those, stated so that a workflow edit that brings
one back fails here rather than on the invoice.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))
#: The longest any one job may be allowed to run. The full warning-clean suite
#: with every optional connector is the slowest job, at 90.
MAX_TIMEOUT_MINUTES = 90


def _load(path: Path) -> dict:
    # BaseLoader keeps `on` a string key instead of turning it into True.
    return yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)


def _jobs():
    for path in WORKFLOWS:
        for name, job in _load(path)["jobs"].items():
            yield pytest.param(path.name, name, job, id=f"{path.name}:{name}")


def test_the_workflows_were_found():
    assert len(WORKFLOWS) >= 5, "every rule below would pass vacuously"


@pytest.mark.parametrize(("workflow", "name", "job"), list(_jobs()))
def test_every_job_has_a_timeout(workflow, name, job):
    """Without one a hung step runs for six hours and bills all of them."""
    if "uses" in job:  # a reusable-workflow call; the callee sets its own
        return
    timeout = job.get("timeout-minutes")
    assert timeout is not None, f"{workflow}: job {name!r} has no timeout-minutes"
    assert int(timeout) <= MAX_TIMEOUT_MINUTES, (
        f"{workflow}: job {name!r} may run {timeout} minutes"
    )


@pytest.mark.parametrize(("workflow", "name", "job"), list(_jobs()))
def test_expensive_runners_wait_for_a_public_repository(workflow, name, job):
    """Windows bills 2x and macOS 10x a Linux minute on a private repository."""
    # Only `runs-on` and the matrix choose the runner. A step's script may
    # name a platform without running on it, as the PyPI preflight does when
    # it checks that the Windows and macOS jobs passed.
    text = json.dumps([job.get("runs-on"), job.get("strategy")])
    if not re.search(r"windows|macos", text, re.IGNORECASE):
        return
    condition = job.get("if", "")
    assert "github.event.repository.private == false" in condition, (
        f"{workflow}: job {name!r} uses a Windows or macOS runner on every run"
    )


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_no_workflow_is_triggered_by_another(path):
    """`workflow_run` chains a second billed run onto every first one."""
    assert "workflow_run" not in _load(path)["on"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_a_schedule_runs_only_when_public_and_changed(path):
    """A scheduled run does work only if it can learn something new for free.

    Every job but the gate must depend on the gate and be conditional on its
    answer; the gate must turn the run off on a private repository and when
    main has not moved.
    """
    workflow = _load(path)
    if "schedule" not in workflow["on"]:
        return
    if path.name == "codeql.yml":
        # Gated on the job itself: code scanning cannot run at all on a
        # private repository without Advanced Security.
        job = workflow["jobs"]["analyze"]
        assert "github.event.repository.private == false" in job["if"]
        return

    jobs = workflow["jobs"]
    assert "gate" in jobs, f"{path.name} is scheduled but has no gate job"
    gate_text = json.dumps(jobs["gate"])
    assert "github.event.repository.private" in gate_text
    assert "git log -1 --since=" in gate_text
    for name, job in jobs.items():
        if name == "gate":
            continue
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        assert "gate" in needs, f"{path.name}: job {name!r} does not wait for gate"
        assert "needs.gate.outputs.run == 'true'" in job.get("if", ""), (
            f"{path.name}: job {name!r} runs whatever the gate decides"
        )


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_a_newer_push_cancels_the_run_it_supersedes(path):
    workflow = _load(path)
    if not {"push", "pull_request"} & set(workflow["on"]):
        return
    if path.name in {"docs.yml", "release.yml"}:
        # Cancelling a half-finished deploy or publish is worse than queueing.
        return
    concurrency = workflow.get("concurrency", {})
    assert concurrency.get("cancel-in-progress") == "true", path.name


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_every_uploaded_artifact_expires(path):
    """Artifact storage is billed on a private repository too."""
    for job in _load(path)["jobs"].values():
        for step in job.get("steps", []):
            if str(step.get("uses", "")).startswith("actions/upload-artifact@"):
                assert "retention-days" in step.get("with", {}), (
                    f"{path.name}: {step.get('name', step['uses'])}"
                )


def _supported_pythons() -> list[str]:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    return re.findall(r"Programming Language :: Python :: (3\.\d+)", pyproject)


def test_the_test_matrix_narrows_only_for_private_pull_requests():
    """Pull requests on a private repository test the ends of the range;
    every other run, and every run once public, tests every version."""
    versions = _load(REPO_ROOT / ".github" / "workflows" / "ci.yml")["jobs"]["test"][
        "strategy"
    ]["matrix"]["python-version"]
    match = re.fullmatch(
        r"\$\{\{ fromJSON\(github\.event_name == 'pull_request' && "
        r"github\.event\.repository\.private && '(\[.*?\])' \|\| '(\[.*?\])'\) \}\}",
        versions,
    )
    assert match, versions
    narrow, full = (json.loads(group) for group in match.groups())
    supported = sorted(
        _supported_pythons(), key=lambda v: tuple(map(int, v.split(".")))
    )

    assert full == supported
    assert narrow == [supported[0], supported[-1]]


def test_dependabot_opens_pull_requests_monthly():
    """Each Dependabot pull request runs the full CI workflow."""
    config = yaml.safe_load(
        (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    )
    intervals = {
        u["package-ecosystem"]: u["schedule"]["interval"] for u in config["updates"]
    }
    assert intervals and set(intervals.values()) == {"monthly"}, intervals
