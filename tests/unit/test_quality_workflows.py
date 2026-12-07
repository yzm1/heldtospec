"""CI topology must enforce the release promises, not merely describe them."""

import re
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


def _uses_action(step, action):
    return step.get("uses", "").partition("@")[0] == action


def test_every_external_action_is_pinned_to_an_immutable_commit():
    """A mutable release tag must never control CI or release execution."""
    pinned_actions = set()
    failures = []
    reference_pattern = re.compile(
        r"(?P<action>[^@\s]+)@(?P<sha>[0-9a-f]{40})\s+"
        r"#\s+(?P<tag>v\d+\.\d+\.\d+)"
    )

    for path in sorted(WORKFLOWS.glob("*.yml")):
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if "uses:" not in line:
                continue
            reference = line.split("uses:", 1)[1].strip()
            if reference.startswith("./"):
                continue
            match = reference_pattern.fullmatch(reference)
            if match is None:
                failures.append(f"{path.name}:{line_number}: {reference}")
                continue
            pinned_actions.add(match.group("action"))

    assert not failures, (
        "external actions must use a full 40-character commit SHA followed by "
        f"an exact release comment: {failures}"
    )
    assert len(pinned_actions) >= 8, "action discovery passed vacuously"


def test_prose_review_blocks_new_violations_and_publishes_a_ranked_report():
    job = _workflow("ci.yml")["jobs"]["prose"]
    commands = _run_text(job)
    vale = next(
        step for step in job["steps"] if _uses_action(step, "vale-cli/vale-action")
    )

    assert "python tools/check_prose.py" in commands
    assert 'cat prose-quality.md >> "$GITHUB_STEP_SUMMARY"' in commands
    assert vale["with"]["version"] == "3.20.0"
    assert vale["with"]["sync"] == "true"
    assert vale["with"]["min_alert_level"] == "suggestion"
    assert vale["with"]["fail_level"] == "error"
    assert vale["with"]["filter_mode"] == "added"
    assert vale["with"]["glob"] == "*.{md,txt}"
    for public_surface in (
        "SUPPORT.md",
        ".github",
        "docs",
        "examples",
        "packages",
        "benchmarks",
        "completions",
        "src",
        "tests",
    ):
        assert public_surface in vale["with"]["files"]


def test_prose_style_is_pinned_and_project_rules_are_blocking():
    config = (REPO_ROOT / ".vale.ini").read_text(encoding="utf-8")

    assert (
        "Packages = https://github.com/vale-cli/Google/releases/download/"
        "v0.7.1/Google.zip"
    ) in config
    assert "BasedOnStyles = Google, HeldToSpec" in config
    assert "[docs/llms.txt]" in config

    project_style = REPO_ROOT / ".github" / "styles" / "HeldToSpec"
    for rule in ("Headings.yml", "Passive.yml", "Terms.yml", "Wordiness.yml"):
        definition = yaml.load(
            (project_style / rule).read_text(encoding="utf-8"),
            Loader=yaml.BaseLoader,
        )
        assert definition["level"] == "error"


def test_dependabot_keeps_immutable_action_pins_current():
    config = yaml.load(
        (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    ecosystems = {update["package-ecosystem"] for update in config["updates"]}
    assert "github-actions" in ecosystems


def test_dependency_audit_covers_every_shipped_project_and_keeps_evidence():
    workflow = _workflow("ci.yml")
    job = workflow["jobs"]["security"]
    commands = _run_text(job)
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    supported = {
        classifier.rsplit("::", 1)[1].strip()
        for classifier in project["classifiers"]
        if classifier.startswith("Programming Language :: Python :: 3.")
    }
    shipped_projects = {
        str(path.parent.relative_to(REPO_ROOT))
        for path in (REPO_ROOT / "packages").glob("*/pyproject.toml")
    }

    assert len(shipped_projects) >= 3, "satellite discovery passed vacuously"
    assert set(job["strategy"]["matrix"]["python-version"]) == supported
    assert job["strategy"]["fail-fast"] == "false"
    assert "tools/export_dependency_audit_requirements.py" in commands
    assert "dependency-audit/requirements" in commands
    assert "dependency-audit/requirements/*.txt" in commands
    assert "-m pip_audit" in commands
    assert "--dry-run --ignore-installed --report" in commands
    assert "--no-deps --disable-pip" in commands
    assert "--strict" in commands
    assert "--format=json" in commands
    assert "dependency-audit/reports/${label}.json" in commands
    assert '--requirement "$requirements"' in commands
    assert "|| status=1" in commands
    assert 'exit "$status"' in commands
    assert "requirements/ci-tools.txt" in commands
    assert "pip install pip-audit" not in commands

    upload = next(
        step for step in job["steps"] if _uses_action(step, "actions/upload-artifact")
    )
    assert upload["if"] == "always()"
    assert upload["with"] == {
        "retention-days": "14",
        "name": "dependency-audit-evidence-${{ matrix.python-version }}",
        "path": "dependency-audit/",
        "if-no-files-found": "error",
    }


def test_secret_scan_covers_full_history_with_verified_tooling():
    workflow = _workflow("ci.yml")
    job = workflow["jobs"]["secrets"]
    commands = _run_text(job)
    checkout = next(
        step for step in job["steps"] if _uses_action(step, "actions/checkout")
    )

    assert checkout["with"]["fetch-depth"] == "0"
    assert 'GITLEAKS_VERSION: "8.30.0"' in (
        WORKFLOWS.joinpath("ci.yml").read_text(encoding="utf-8")
    )
    assert "79a3ab579b53f71efd634f3aaf7e04a0fa0cf206b7ed434638d1547a2470a66e" in str(
        job
    )
    assert "sha256sum --check" in commands
    assert 'gitleaks" git . --redact=100 --verbose' in commands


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


def test_installed_artifacts_execute_and_assert_a_real_quickstart():
    ci_commands = _run_text(_workflow("ci.yml")["jobs"]["artifact-smoke"])
    release_commands = _run_text(_workflow("release.yml")["jobs"]["build"])

    for commands in (ci_commands, release_commands):
        assert "id,name\\n1,Ada\\n2,Grace\\n" in commands
        assert "-c config.yaml --format json --out results.json" in commands
        assert 'payload[0]["task_name"] == "row_check"' in commands
        assert 'payload[0]["metric"] == "row_count"' in commands
        assert 'payload[0]["value"] == 2' in commands


def test_pr_benchmarks_compare_base_and_current_on_the_same_runner():
    job = _workflow("ci.yml")["jobs"]["benchmark"]
    commands = _run_text(job)
    checkout = next(
        step for step in job["steps"] if _uses_action(step, "actions/checkout")
    )
    upload = next(
        step for step in job["steps"] if _uses_action(step, "actions/upload-artifact")
    )

    assert checkout["with"]["fetch-depth"] == "0"
    assert "github.event.pull_request.base.sha || github.event.before" in str(job)
    assert "git worktree add --detach" in commands
    assert 'git worktree add --detach "$GITHUB_WORKSPACE/.benchmark-base"' in commands
    assert 'export PYTHONPATH="$GITHUB_WORKSPACE/.benchmark-base/src"' in commands
    assert 'export PYTHONPATH="$GITHUB_WORKSPACE/src"' in commands
    assert (
        commands.count("assert pathlib.Path(heldtospec.__file__).is_relative_to") == 2
    )
    assert "--baseline benchmark_base_results.json" in commands
    assert "benchmarks/benchmark_baseline.json" not in commands
    assert set(upload["with"]["path"].splitlines()) == {
        "benchmark_base_results.json",
        "benchmark_results.json",
    }


def test_ci_builds_once_then_consumers_download_exact_artifacts():
    workflow = _workflow("ci.yml")
    package = workflow["jobs"]["package"]
    build_commands = _run_text(package)
    assert build_commands.count("python -m build --outdir") == 2
    assert "tools/normalize_distributions.py" in build_commands
    assert 'cmp "$artifact"' in build_commands
    assert any(
        _uses_action(step, "actions/upload-artifact")
        and step.get("with", {}).get("name") == "core-distributions"
        for step in package["steps"]
    )

    for name in ("artifact-smoke", "plugin-scaffold"):
        job = workflow["jobs"][name]
        assert job["needs"] == "package"
        assert any(
            _uses_action(step, "actions/download-artifact")
            and step.get("with", {}).get("name") == "core-distributions"
            for step in job["steps"]
        )

    extension_smoke = workflow["jobs"]["extension-smoke"]
    assert set(extension_smoke["needs"]) == {"package", "extensions"}
    downloaded = {
        step.get("with", {}).get("name")
        for step in extension_smoke["steps"]
        if _uses_action(step, "actions/download-artifact")
    }
    assert downloaded == {
        "core-distributions",
        "${{ matrix.package }}-distributions",
    }


def test_extension_smoke_contract_matches_each_package_manifest():
    workflow = _workflow("ci.yml")
    job = workflow["jobs"]["extension-smoke"]
    packages = job["strategy"]["matrix"]["package"]
    commands = _run_text(job)

    assert set(packages) == {
        "heldtospec-llm",
        "heldtospec-ml",
        "heldtospec-stats",
    }
    expected_plugins = {
        "heldtospec-llm": ["heldtospec_llm"],
        "heldtospec-ml": ["heldtospec_ml"],
        "heldtospec-stats": [],
    }
    for package in packages:
        with (REPO_ROOT / "packages" / package / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream)["project"]
        registered = project.get("entry-points", {}).get("heldtospec.metrics", {})
        assert sorted(registered) == expected_plugins[package]

    assert '["${{ matrix.package }}"]' in commands
    assert "assert len(matches) == (1 if expected_name else 0)" in commands
    assert "assert before == after == expected" in commands


def test_extension_artifacts_are_smoked_on_every_supported_python():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        project = tomllib.load(stream)["project"]
    supported = {
        classifier.rsplit("::", 1)[1].strip()
        for classifier in project["classifiers"]
        if classifier.startswith("Programming Language :: Python :: 3.")
    }
    job = _workflow("ci.yml")["jobs"]["extension-smoke"]
    matrix = job["strategy"]["matrix"]
    commands = _run_text(job)

    assert set(matrix["python-version"]) == supported
    assert "dist/extension/*.whl" in commands
    assert "dist/extension/*.tar.gz" in commands
    assert "matrix.python-version == '3.12'" in str(job)

    for package in matrix["package"]:
        with (REPO_ROOT / "packages" / package / "pyproject.toml").open("rb") as stream:
            extension = tomllib.load(stream)["project"]
        classifiers = {
            classifier.rsplit("::", 1)[1].strip()
            for classifier in extension["classifiers"]
            if classifier.startswith("Programming Language :: Python :: 3.")
        }
        assert extension["requires-python"] == project["requires-python"]
        assert classifiers == supported


def test_coverage_job_enforces_all_documented_dimensions():
    job = _workflow("ci.yml")["jobs"]["coverage"]
    commands = _run_text(job)

    assert "--cov-branch" in commands
    assert "tools/check_coverage.py coverage.json" in commands
    assert "diff-cover coverage.xml" in commands
    assert "--fail-under=95" in commands
    assert "-W error" in commands
    assert "requirements/ci-tools.txt" in commands
    assert "pip install pytest-cov diff-cover" not in commands


def test_ci_executables_are_exactly_pinned():
    requirements = (
        REPO_ROOT.joinpath("requirements", "ci-tools.txt")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    pins = [line for line in requirements if line and not line.startswith("#")]

    # Exact, not a range: a gate whose tool can change under it is not a gate.
    # The versions themselves are Dependabot's to move, so they are not
    # repeated here, where every bump would have to be made twice.
    assert all(re.fullmatch(r"[a-z0-9-]+==[0-9]+(\.[0-9]+)*", pin) for pin in pins), (
        pins
    )
    assert sorted(pin.partition("==")[0] for pin in pins) == [
        "diff-cover",
        "filelock",
        "pip-audit",
        "pytest-cov",
    ]


def test_release_publishing_is_manual_protected_and_uses_verified_files():
    workflow = _workflow("release.yml")
    build = workflow["jobs"]["build"]
    build_actions = [step.get("uses", "").partition("@")[0] for step in build["steps"]]
    build_commands = _run_text(build)

    for target in ("testpypi", "pypi"):
        verify = workflow["jobs"][f"verify-{target}"]
        assert verify["needs"] == ["build", f"publish-{target}"]
        assert (
            f"verify_index_release.py {target} dist --download-to {target}"
            in _run_text(verify)
        )

        preflight = workflow["jobs"][f"preflight-{target}"]
        assert f"verify_index_release.py {target} dist" in _run_text(preflight)
        if target == "pypi":
            assert "verify-testpypi" in preflight["needs"]
            commands = _run_text(preflight)
            assert "required_reviewers" in commands
            assert "deployment-branch-policies" in commands
            assert '.type == "tag"' in commands
            assert "head_sha" in commands
            for platform in ("windows-latest", "macos-latest"):
                for version in ("3.10", "3.14"):
                    assert f"Test {platform} Python {version}" in commands

        publish = workflow["jobs"][f"publish-{target}"]
        assert publish["needs"] == ["build", f"preflight-{target}"]
        assert all("run" not in step for step in publish["steps"])
        assert not any(
            _uses_action(step, "actions/checkout") for step in publish["steps"]
        )
        assert publish["environment"] == target
        assert "workflow_dispatch" in publish["if"]
        assert f"inputs.publish_target == '{target}'" in publish["if"]
        assert any(
            _uses_action(step, "actions/download-artifact")
            and step.get("with", {}).get("artifact-ids")
            == "${{ needs.build.outputs.distributions }}"
            and step.get("with", {}).get("path") == "dist"
            for step in publish["steps"]
        )
        assert any(
            _uses_action(step, "pypa/gh-action-pypi-publish")
            and step.get("with", {}).get("packages-dir") == "dist/"
            for step in publish["steps"]
        )

    assert build_actions.count("actions/attest") == 2
    assert "cyclonedx-py" in build_commands
    assert "sha256sum" in build_commands
    assert "requirements/quality-tools.txt" in build_commands
    assert "requirements/release-tools.txt" in build_commands
    assert "boundver.__version__ == '0.19.0'" in build_commands
    assert "boundver verify --source head --transitive" in build_commands
    assert "verify_release_readiness.py --candidate" in build_commands
    assert 'test "$INSTALLED_VERSION" = "$EXPECTED_VERSION"' in build_commands
    assert 'test "$CLI_VERSION" = "heldtospec $EXPECTED_VERSION"' in build_commands
    assert "RootConfig.model_json_schema" in build_commands
    assert "documented_result_version = match.group(1)" in build_commands
    assert (
        "ValidationResult.schema_version == documented_result_version" in build_commands
    )


def test_release_sbom_describes_the_candidate_environment_not_its_generator():
    build = _workflow("release.yml")["jobs"]["build"]
    step = next(
        step
        for step in build["steps"]
        if step.get("name", "").endswith("CycloneDX SBOM")
    )
    commands = step["run"]
    lines = commands.splitlines()

    target = next(line for line in lines if "cyclonedx-py" in line)
    assert 'environment "$RUNNER_TEMP/release-smoke/bin/python"' in target
    assert 'python -m pip install "cyclonedx-bom==7.3.1"' in commands
    assert "--output-reproducible" in commands
    assert "--pyproject pyproject.toml" in commands
    assert "--mc-type library" in commands
    assert (
        '"$RUNNER_TEMP/release-smoke/bin/python" -m pip uninstall --yes pip' in commands
    )
    assert "sbom-environment" not in commands
    assert "non-runtime SBOM components" in commands
    assert 'root["type"] == "library"' in commands
    assert 'root["name"] == project["name"]' in commands
    assert 'root["version"] == project["version"]' in commands


def test_release_sbom_has_the_serial_number_attestation_requires():
    """actions/attest rejects CycloneDX without a serialNumber ("Unsupported
    SBOM format"), and --output-reproducible leaves it out. The first release
    run after the repository went public failed exactly there. The serial must
    be derived from the wheel, not random, or the SBOM stops being
    reproducible."""
    build = _workflow("release.yml")["jobs"]["build"]
    step = next(
        step
        for step in build["steps"]
        if step.get("name", "").endswith("CycloneDX SBOM")
    )
    commands = step["run"]

    assert 'sbom["serialNumber"] = uuid.uuid5(' in commands
    assert "uuid4" not in commands
    assert "digest" in commands.split('sbom["serialNumber"]')[1].split(".urn")[0]

    candidate_install = next(
        line
        for line in _run_text(build).splitlines()
        if 'release-smoke/bin/pip" install dist/release/' in line
    )
    assert "cyclonedx-bom" not in candidate_install
    assert all(
        "cyclonedx-bom" not in line
        for line in _run_text(build).splitlines()
        if "release-smoke" in line
    )


def test_changelog_has_an_unreleased_section_ahead_of_the_current_version():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        version = tomllib.load(stream)["project"]["version"]
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    assert changelog.index("## [Unreleased]") < changelog.index(f"## [{version}]")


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


def test_nightly_runs_the_remaining_benchmark_families():
    workflow = _workflow("nightly.yml")
    job = workflow["jobs"]["comprehensive-benchmarks"]
    commands = _run_text(job)

    assert "benchmarks/ci_runner.py" in commands
    assert "--profile nightly" in commands
    assert ".[memory,excel,xml,streaming]" in commands
    assert "fastavro" in commands
    assert "continue-on-error" not in str(job)


def test_scheduled_benchmarks_retain_history_and_notify_on_regression():
    workflow = _workflow("nightly.yml")
    comprehensive = _run_text(workflow["jobs"]["comprehensive-benchmarks"])
    connectors = _run_text(workflow["jobs"]["connector-benchmarks"])
    notification = workflow["jobs"]["benchmark-notification"]

    assert "benchmarks/check_scaling.py" in comprehensive
    assert "benchmarks/benchmark_history.py" in comprehensive
    assert "--profile connectors" in connectors
    assert "SQLite, DuckDB, and streaming JSON" in str(
        workflow["jobs"]["connector-benchmarks"]
    )
    assert "gh issue create" in _run_text(notification)
    assert "gh issue close" in _run_text(notification)
    for job_name in (
        "streaming-memory",
        "comprehensive-benchmarks",
        "connector-benchmarks",
    ):
        uploads = [
            step
            for step in workflow["jobs"][job_name]["steps"]
            if _uses_action(step, "actions/upload-artifact")
        ]
        assert uploads[-1]["with"]["retention-days"] == "90"


def test_weekly_soak_and_manual_external_connectors_are_automated():
    soak = _workflow("benchmark-soak.yml")
    external = _workflow("benchmark-external.yml")
    soak_commands = _run_text(soak["jobs"]["soak"])

    assert soak["on"]["schedule"]
    assert "--duration-seconds 900" in soak_commands
    assert "benchmarks/benchmark_history.py" in soak_commands
    assert "gh issue create" in _run_text(soak["jobs"]["notification"])
    assert "workflow_dispatch" in external["on"]
    assert "connector_postgres_external" in _run_text(external["jobs"]["postgres"])
    assert "connector_s3_external" in _run_text(external["jobs"]["s3"])


def test_quality_standard_ci_topology_matches_workflows():
    standard = (REPO_ROOT / "docs" / "QUALITY_STANDARD.md").read_text(encoding="utf-8")
    topology = standard.split("## CI topology", 1)[1].split("## Change discipline", 1)[
        0
    ]
    normalized_topology = " ".join(topology.split())
    ci = _workflow("ci.yml")
    nightly = _workflow("nightly.yml")
    nightly_commands = "\n".join(_run_text(job) for job in nightly["jobs"].values())

    assert {"push", "pull_request"} <= set(ci["on"])
    conditional = {name for name, job in ci["jobs"].items() if "if" in job}
    assert conditional == {"cross-platform"}
    assert (
        "github.event_name == 'workflow_dispatch'" in ci["jobs"]["cross-platform"]["if"]
    )
    assert "Every pull request and push to `main`" in normalized_topology
    assert "satellite builds" in normalized_topology
    assert "every supported Python" in normalized_topology

    claims_prerelease_audit = "dependency pre-release compatibility" in topology
    implements_prerelease_audit = bool(
        re.search(r"(?:^|\s)--pre(?:\s|$)", nightly_commands)
    )
    assert claims_prerelease_audit == implements_prerelease_audit
    assert "all optional connectors" in normalized_topology
    assert ".[dev,all]" in nightly_commands
    assert "property campaigns" in normalized_topology
    assert "--hypothesis-show-statistics" in nightly_commands
    assert "streaming-memory" in normalized_topology
    assert "scale/stress/difficult-data families" in normalized_topology


def test_pytest_warnings_are_errors_by_default():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        config = tomllib.load(stream)

    assert config["tool"]["pytest"]["ini_options"]["filterwarnings"] == ["error"]
