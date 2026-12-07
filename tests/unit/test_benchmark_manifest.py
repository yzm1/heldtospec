"""Every focused benchmark must declare, truthfully, whether CI runs it."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BENCHMARK_DIR = REPO_ROOT / "benchmarks"
WORKFLOW_DIR = REPO_ROOT / ".github" / "workflows"
sys.path.insert(0, str(BENCHMARK_DIR))
workloads = importlib.import_module("workloads")


def _manifest() -> dict:
    return json.loads(
        (BENCHMARK_DIR / "benchmark_manifest.json").read_text(encoding="utf-8")
    )


def test_every_focused_benchmark_script_has_an_automation_tier() -> None:
    scripts = {path.name for path in BENCHMARK_DIR.glob("bench_*.py")}
    declared = set(_manifest()["scripts"])

    assert declared == scripts


def test_a_script_tier_matches_whether_a_workflow_runs_it() -> None:
    """`manual` means no workflow runs the script; any other tier means one does.

    Every script once claimed a `pr` or `nightly` tier while CI ran only
    `bench_streaming.py`; the rest were covered, at most, by similar
    `ci_runner.py` workloads.
    """
    workflows = "\n".join(
        path.read_text(encoding="utf-8") for path in WORKFLOW_DIR.glob("*.yml")
    )
    for name, entry in _manifest()["scripts"].items():
        run_by_ci = f"benchmarks/{name}" in workflows
        assert entry["tier"] in {"manual", "pr", "nightly"}, name
        assert (entry["tier"] != "manual") == run_by_ci, (
            f"{name}: tier {entry['tier']!r} but run by a workflow: {run_by_ci}"
        )


def test_manifest_accounts_for_every_profile_workload() -> None:
    manifest = _manifest()
    profiles = ("pr", "nightly", "connectors", "external")
    profile_names = {
        item.name
        for profile in profiles
        for item in workloads.workloads_for_profile(profile)
    }
    declared = list(manifest["cross_cutting_workloads"])
    for entry in manifest["scripts"].values():
        declared.extend(entry.get("workloads", []))
    for entry in manifest["extended_profiles"].values():
        declared.extend(entry["workloads"])

    assert set(declared) == profile_names
    assert all(declared.count(name) >= 1 for name in profile_names)


def test_workload_names_are_unique_and_resolvable() -> None:
    cases = tuple(
        case
        for profile in ("pr", "nightly", "connectors", "external")
        for case in workloads.workloads_for_profile(profile)
    )
    names = [case.name for case in cases]

    assert len(names) == len(set(names))
    assert all(workloads.workload_by_name(case.name) is case for case in cases)


def test_streaming_benchmark_has_a_blocking_nightly_command() -> None:
    entry = _manifest()["scripts"]["bench_streaming.py"]

    assert entry["tier"] == "nightly"
    assert "--max-growth-mib" in entry["command"]
    assert "--max-rss-ratio" in entry["command"]
