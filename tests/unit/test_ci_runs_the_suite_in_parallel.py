"""CI must run the suite in parallel, and with the distribution that is safe.

The serial suite takes 45m37s, measured with nothing else running. The CI
test job's limit is 45 minutes. Left alone it would have failed on timeout
across all five Python versions, reporting nothing about the code — the
worst kind of red build, because it looks like a problem with the change.

Two things are asserted, and the second is the one worth having.

`-n auto` alone would be a trap. The default `load` distribution hands
individual tests to workers, splitting files across them, and this suite has
a process-global metric registry — three tests found during one audit
depended on state another file had registered. `--dist loadfile` keeps a
file's tests together, which is what makes the parallel run reproduce the
serial one. Measured at both widths with no failures: 12m16s on four
workers, 8m11s on eight.
"""

import pathlib
import re

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CI = REPO_ROOT / ".github" / "workflows" / "ci.yml"


NIGHTLY = REPO_ROOT / ".github" / "workflows" / "nightly.yml"


def _suite_steps() -> dict[str, str]:
    """Every workflow step that runs the whole suite, by job name.

    Fixing only the job whose limit bit first would have left three others
    serial: `coverage` at 60 minutes with instrumentation on top, nightly at
    90, and `cross-platform` at 60 on Windows and macOS -- the slowest
    runners, in a job gated on the repository being public, so it would first
    run at the moment of going open source.
    """
    found: dict[str, str] = {}
    for path in (CI, NIGHTLY):
        workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
        for job, config in workflow.get("jobs", {}).items():
            for step in config.get("steps", []):
                run = str(step.get("run", ""))
                if "pytest tests/ " in run or run.strip().endswith("pytest tests/"):
                    found[f"{path.name}:{job}"] = run
    assert found, "no workflow step runs the suite any more"
    return found


@pytest.fixture(scope="module")
def test_step() -> str:
    workflow = yaml.safe_load(CI.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["test"]["steps"]
    for step in steps:
        run = step.get("run", "")
        if "pytest tests/" in run:
            return run
    raise AssertionError("the CI test job no longer runs `pytest tests/`")


def test_the_suite_runs_in_parallel(test_step: str):
    assert re.search(r"-n\s+(auto|\d+)", test_step), (
        "CI runs the suite serially again. It took 45m37s against this job's "
        "45-minute limit, so it would fail on timeout rather than on a test."
    )


def test_the_distribution_keeps_each_file_on_one_worker(test_step: str):
    assert "--dist loadfile" in test_step, (
        "CI parallelises without `--dist loadfile`. The default `load` splits "
        "a file's tests across workers, and this suite has a process-global "
        "metric registry that has already produced order-dependent tests. "
        "Without loadfile those become intermittent failures that look random."
    )


def test_the_job_still_has_a_timeout(test_step: str):
    """Parallelism is not a reason to remove the limit that caught this."""
    workflow = yaml.safe_load(CI.read_text(encoding="utf-8"))

    assert workflow["jobs"]["test"].get("timeout-minutes"), (
        "the test job lost its timeout; a hung suite would burn a full "
        "GitHub-hosted runner allowance instead of failing"
    )


def test_xdist_is_installed_by_the_dev_extra():
    """The documented command has to work from a fresh dev install."""
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    dev = config["project"]["optional-dependencies"]["dev"]

    assert any("pytest-xdist" in entry for entry in dev), (
        "CONTRIBUTING documents `-n auto` but the dev extra does not install "
        "pytest-xdist"
    )


@pytest.mark.parametrize("job", sorted(_suite_steps()))
def test_every_job_that_runs_the_suite_runs_it_in_parallel(job: str):
    """Not just the one whose timeout bit first.

    The property-campaign step in nightly is deliberately excluded: it runs a
    subset, and Hypothesis prints statistics that interleaving would make
    unreadable.
    """
    run = _suite_steps()[job]

    assert re.search(r"-n\s+(auto|\d+)", run), (
        f"{job} runs the whole suite serially. Serial measured 45m37s, and "
        "every job that runs it has a limit of 60 minutes or less."
    )
    assert "--dist loadfile" in run, (
        f"{job} parallelises without `--dist loadfile`, which is what keeps a "
        "file's tests on one worker. This suite has a process-global metric "
        "registry and has produced order-dependent tests."
    )
