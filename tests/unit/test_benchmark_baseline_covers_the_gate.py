"""The committed baseline must cover every metric the CI gate measures.

`check_regression.py` reports a metric with no baseline entry as

    NEW: ingest_csv_100000 has no baseline yet

and `NEW` never fails - which is right, because a genuinely new metric has
nothing to regress against. The consequence is that the gate's *coverage* is
whatever `benchmark_baseline.json` happens to contain, and nothing checked that
it stayed complete. Measured, by deleting one of the eight entries:

    NEW: ingest_csv_100000 has no baseline yet
    No benchmark regressions detected.          exit 0

    ... and with that same metric 10x slower:
    No benchmark regressions detected.          exit 0

A tenfold regression passing a green gate, because one line went missing from a
hand-maintained JSON file. `.github/workflows/ci.yml` runs this gate on every
push, so silently gating less is indistinguishable from gating.

The expected names are re-derived by running `ci_runner` with its measurement
stubbed out, rather than written down here - a hard-coded list would drift from
the runner exactly the way the baseline did.
"""

import importlib
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
# `ci_runner` imports its sibling `generate_test_data`, so the benchmarks
# directory has to be importable - same approach as test_benchmark_regression.py.
sys.path.insert(0, str(REPO_ROOT / "benchmarks"))
ci_runner = importlib.import_module("ci_runner")
check_regression = importlib.import_module("check_regression")

BASELINE = REPO_ROOT / "benchmarks" / "benchmark_baseline.json"


@pytest.fixture
def emitted(tmp_path, monkeypatch) -> dict[str, dict]:
    """What `ci_runner` actually reports, with the timing stubbed out."""
    monkeypatch.setattr(
        ci_runner, "ensure_data", lambda rows, fmt, out_dir: out_dir / f"{rows}.{fmt}"
    )
    monkeypatch.setattr(
        ci_runner,
        "bench_load",
        lambda file_path, expected_rows, *, iterations, warmups: (0.25, 3.5),
    )
    output = tmp_path / "report.json"
    assert (
        ci_runner.main(
            [
                "--output",
                str(output),
                "--data-dir",
                str(tmp_path / "d"),
                "--iterations",
                "1",
                "--warmups",
                "0",
            ]
        )
        == 0
    )
    report = json.loads(output.read_text(encoding="utf-8"))
    return {record["name"]: record for record in report["results"]}


@pytest.fixture
def baseline() -> dict[str, check_regression.Measurement]:
    return check_regression.load_report(BASELINE)


def test_the_baseline_gates_every_metric_the_runner_emits(emitted, baseline):
    ungated = sorted(set(emitted) - set(baseline))
    assert not ungated, (
        f"these metrics run in CI but have no baseline, so they are reported as "
        f"NEW and can regress without failing the gate: {ungated}"
    )


def test_the_baseline_holds_no_metrics_the_runner_stopped_emitting(emitted, baseline):
    """A stale entry fails the gate as MISSING on every run - loud, but it
    means the baseline needs regenerating, not that the code regressed."""
    stale = sorted(set(baseline) - set(emitted))
    assert not stale, f"baseline names no longer emitted by ci_runner: {stale}"


@pytest.mark.parametrize("field", ["unit", "direction"])
def test_the_baseline_agrees_with_the_runner_on_the_contract(emitted, baseline, field):
    """`compare_reports` fails a metric whose unit or direction moved, so a
    baseline disagreeing with the runner blocks CI until someone notices."""
    mismatched = {
        name: (getattr(baseline[name], field), record[field])
        for name, record in emitted.items()
        if name in baseline and getattr(baseline[name], field) != record[field]
    }
    assert not mismatched, (
        f"{field} disagrees between baseline and runner: {mismatched}"
    )


def test_the_committed_baseline_is_loadable_by_the_gate_itself(baseline):
    """It is validated by the same loader CI uses, so a malformed baseline is
    caught here rather than in a push that fails for an unrelated reason."""
    assert baseline, "baseline parsed to no measurements"
    assert all(measure.value >= 0 for measure in baseline.values())
