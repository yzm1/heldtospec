"""CI topology must enforce the release promises, not merely describe them."""

from pathlib import Path

import yaml

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 compatibility
    import tomli as tomllib

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"


def _workflow(name):
    return yaml.load((WORKFLOWS / name).read_text(), Loader=yaml.BaseLoader)


def _run_text(job):
    return "\n".join(
        step.get("run", "") for step in job["steps"] if isinstance(step, dict)
    )


def test_artifact_smoke_matrix_matches_every_supported_python():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    supported = {
        classifier.rsplit("::", 1)[1].strip()
        for classifier in project["classifiers"]
        if classifier.startswith("Programming Language :: Python :: 3.")
    }
    workflow = _workflow("ci.yml")
    rows = workflow["jobs"]["artifact-smoke"]["strategy"]["matrix"]["include"]
    wheels = {row["python-version"] for row in rows if row["kind"] == "wheel"}

    assert wheels == supported
    assert any(row["kind"] == "sdist" for row in rows)
    assert workflow["jobs"]["artifact-smoke"]["needs"] == "package"


def test_ci_builds_once_then_consumers_download_exact_artifacts():
    workflow = _workflow("ci.yml")
    package = workflow["jobs"]["package"]
    build_commands = _run_text(package)
    assert build_commands.count("python -m build --outdir") == 2
    assert "tools/normalize_distributions.py" in build_commands
    assert 'cmp "$artifact"' in build_commands
    assert any(
        step.get("uses") == "actions/upload-artifact@v4"
        and step.get("with", {}).get("name") == "core-distributions"
        for step in package["steps"]
    )

    for name in ("artifact-smoke", "plugin-scaffold", "extensions"):
        job = workflow["jobs"][name]
        assert job["needs"] == "package"
        assert any(
            step.get("uses") == "actions/download-artifact@v4"
            and step.get("with", {}).get("name") == "core-distributions"
            for step in job["steps"]
        )


def test_coverage_job_enforces_all_documented_dimensions():
    job = _workflow("ci.yml")["jobs"]["coverage"]
    commands = _run_text(job)

    assert "--cov-branch" in commands
    assert "tools/check_coverage.py coverage.json" in commands
    assert "diff-cover coverage.xml" in commands
    assert "--fail-under=95" in commands
    assert "-W error" in commands


def test_release_publishing_is_manual_protected_and_uses_verified_files():
    workflow = _workflow("release.yml")
    publish = workflow["jobs"]["publish"]
    build = workflow["jobs"]["build"]
    build_actions = [step.get("uses") for step in build["steps"]]
    build_commands = _run_text(build)

    assert publish["needs"] == "build"
    assert publish["environment"] == "pypi"
    assert "workflow_dispatch" in publish["if"]
    assert "inputs.publish" in publish["if"]
    assert any(
        step.get("uses") == "pypa/gh-action-pypi-publish@release/v1"
        and step.get("with", {}).get("packages-dir") == "dist/"
        for step in publish["steps"]
    )
    assert build_actions.count("actions/attest@v4") == 2
    assert "cyclonedx-py" in build_commands
    assert "sha256sum" in build_commands


def test_nightly_streaming_job_is_scheduled_and_blocking():
    workflow = _workflow("nightly.yml")
    assert workflow["on"]["schedule"]
    job = workflow["jobs"]["streaming-memory"]
    commands = _run_text(job)

    assert "benchmarks/bench_streaming.py" in commands
    assert "--lower-rows 1000000" in commands
    assert "--upper-rows 8000000" in commands
    assert "--max-growth-mib 256" in commands
    assert "continue-on-error" not in str(job)


def test_pytest_warnings_are_errors_by_default():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        config = tomllib.load(stream)

    assert config["tool"]["pytest"]["ini_options"]["filterwarnings"] == ["error"]
