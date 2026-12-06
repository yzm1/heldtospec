"""`bandit` must keep running, not have been run once.

It found the health server publishing `/health`, `/ready` and `/metrics` on
every interface by default — the kind of default nobody re-reads after writing
it, and exactly what a scheduled scan is for. Running it manually during an
audit catches that once; wiring it in catches the next one.

The configuration lives in `pyproject.toml` under `[tool.bandit]`, where every
skip carries the reason it is a skip rather than a finding. Individual false
positives carry `# nosec <id>` at the site with the reason beside them, so a
suppression can be argued with rather than merely obeyed.
"""

import pathlib

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github/workflows/ci.yml"


def _bandit_config() -> dict:
    with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
        return tomllib.load(handle)["tool"]["bandit"]


def test_ci_runs_the_scan():
    workflow = yaml.safe_load(WORKFLOW.read_text())
    runs = [
        str(step.get("run", ""))
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
    ]

    assert any("bandit" in run for run in runs), "nothing in CI runs bandit"


def test_the_documented_gate_runs_it_too():
    """CONTRIBUTING is what a contributor runs before opening a pull request."""
    assert "bandit" in (REPO_ROOT / "CONTRIBUTING.md").read_text()


def test_every_skip_is_explained():
    """A skip list without reasons is a list nobody can argue with."""
    config_text = (REPO_ROOT / "pyproject.toml").read_text()
    section = config_text.split("[tool.bandit]", 1)[1].split("\n[", 1)[0]

    for skipped in _bandit_config()["skips"]:
        assert skipped in section, f"{skipped} is skipped with no reason given"


def test_the_skips_are_a_deliberate_set():
    """Guard: an empty or runaway skip list would make the scan meaningless."""
    skips = _bandit_config()["skips"]

    assert skips, "no skips at all is suspicious; the noise was real"
    assert len(skips) <= 12, f"{len(skips)} skips is a scan turning into a rubber stamp"


@pytest.mark.parametrize(
    ("path", "test_id"),
    [
        ("src/heldtospec/output/junit.py", "B318"),
        ("src/heldtospec/redaction.py", "B105"),
        ("src/heldtospec/health/server.py", "B104"),
    ],
)
def test_each_inline_suppression_is_still_needed(path, test_id):
    """A `nosec` that suppresses nothing is rot, and this repo has found that
    shape before in exclusion lists."""
    source = (REPO_ROOT / path).read_text()

    assert f"nosec {test_id}" in source, (
        f"{path} no longer suppresses {test_id}; if the code changed, the "
        f"suppression should go with it"
    )
