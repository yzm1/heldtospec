"""`tox` must not be a weaker gate than CI.

A contributor who runs `tox` and sees green, then has CI fail, has been
misled by the tool the project told them to use. Two divergences were found:

  * `tox` did not install the workspace packages. CI installs all three, and
    they register three metrics; the registry sweeps and
    `tests/metrics/test_package_import.py` behave differently depending on
    whether they are present.
  * `tox` ran the suite serially while CI runs it under `pytest-xdist`. That
    is not only slow -- five interpreters at 45 minutes each -- it is a
    different execution model, and this suite has produced order-dependent
    tests.

One suspected divergence turned out not to be real, and is recorded so it is
not "fixed" again: `tox` runs `pytest tests` without `-W error`, but
`pyproject.toml` sets `filterwarnings = ["error"]`, so warnings are errors
either way.
"""

import configparser
import pathlib
import re

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def tox_commands() -> str:
    parser = configparser.ConfigParser()
    parser.read(REPO_ROOT / "tox.ini")
    return parser["testenv"]["commands"]


def _suite_line(commands: str) -> str:
    """The line that runs `tests`, not the one that runs the packages'.

    Searching the whole `commands` block was the first version of this, and
    it could not fail: with the packages line carrying `-n auto`, reverting
    the main suite to serial still matched. Two commands need checking
    separately or neither is really checked.
    """
    for line in commands.splitlines():
        stripped = line.strip()
        if stripped.startswith("pytest") and "packages/" not in stripped:
            return stripped
    raise AssertionError(f"no suite command found in tox commands: {commands!r}")


def test_tox_runs_the_suite_in_parallel_like_ci(tox_commands: str):
    suite = _suite_line(tox_commands)

    assert re.search(r"-n\s+(auto|\d+)", suite), (
        f"tox runs the suite serially while CI runs it in parallel: {suite!r}. "
        "Five interpreters at 45 minutes each is close to four hours, and it "
        "is a different execution model from the one CI verifies."
    )
    assert "--dist loadfile" in suite


def test_the_package_tests_are_parallel_too(tox_commands: str):
    package_line = next(
        line.strip()
        for line in tox_commands.splitlines()
        if line.strip().startswith("pytest") and "packages/" in line
    )

    assert "--dist loadfile" in package_line


def test_tox_runs_the_workspace_package_tests(tox_commands: str):
    for package in ("heldtospec-llm", "heldtospec-ml", "heldtospec-stats"):
        assert f"packages/{package}/tests" in tox_commands, (
            f"tox does not run {package}'s tests; CI does. A green `tox` "
            "would say nothing about a package the contributor just changed."
        )


def test_tox_installs_the_workspace_packages():
    """Running their tests is useless if they are not importable."""
    parser = configparser.ConfigParser()
    parser.read(REPO_ROOT / "tox.ini")
    deps = parser["testenv"].get("deps", "")

    for package in ("heldtospec-llm", "heldtospec-ml", "heldtospec-stats"):
        assert f"packages/{package}" in deps, (
            f"{package} is not installed by the tox test environment, so the "
            "three metrics it registers are absent and the registry sweeps "
            "measure a different set than CI does"
        )


def test_warnings_are_errors_without_tox_saying_so():
    """The divergence that was not one.

    `tox` passes no `-W error`, and does not need to: the setting lives in
    `pyproject.toml`, so every invocation gets it. Asserted here so nobody
    "aligns" tox by adding a flag that is already in effect, and so the
    setting cannot be dropped without this failing.
    """
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib

    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())

    assert config["tool"]["pytest"]["ini_options"]["filterwarnings"] == ["error"]


def test_ci_and_tox_run_the_same_type_check():
    """Divergence here is quieter: both pass, on different file sets."""
    parser = configparser.ConfigParser()
    parser.read(REPO_ROOT / "tox.ini")
    tox_type = parser["testenv:type"]["commands"]

    workflow = yaml.safe_load(
        (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    )
    ci_type = ""
    for job in workflow["jobs"].values():
        for step in job.get("steps", []):
            if "mypy" in str(step.get("run", "")):
                ci_type = str(step["run"])

    assert "packages" in tox_type and "packages" in ci_type, (
        f"tox checks {tox_type!r} and CI checks {ci_type!r}; one of them is "
        "not covering the workspace packages"
    )
