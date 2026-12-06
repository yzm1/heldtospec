"""Benchmark history, scaling, and soak reports stay fail-closed and comparable."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

BENCHMARK_DIR = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(BENCHMARK_DIR))
benchmark_history = importlib.import_module("benchmark_history")
check_regression = importlib.import_module("check_regression")
check_scaling = importlib.import_module("check_scaling")
soak_runner = importlib.import_module("soak_runner")
Measurement = check_regression.Measurement
ReportError = check_regression.ReportError


def _report(path: Path, value: float, *, profile: str = "nightly") -> Path:
    path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "metadata": {"profile": profile},
                "results": [
                    {
                        "name": "latency",
                        "unit": "seconds",
                        "value": value,
                        "direction": "lower",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    return path


def test_history_starts_without_a_prior_artifact_and_records_identity(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    current = _report(tmp_path / "current.json", 1.0)
    history = tmp_path / "history.json"
    summary = tmp_path / "summary.md"

    assert (
        benchmark_history.main(
            [
                "--current",
                str(current),
                "--history",
                str(history),
                "--summary",
                str(summary),
            ]
        )
        == 0
    )

    payload = json.loads(history.read_text(encoding="utf-8"))
    assert payload["profile"] == "nightly"
    assert payload["runs"][0]["commit"] == "abc123"
    assert payload["runs"][0]["run_id"] == "42"
    assert "starts the history" in summary.read_text(encoding="utf-8")


def test_history_writes_the_regressing_run_before_failing(tmp_path: Path) -> None:
    first = _report(tmp_path / "first.json", 1.0)
    previous = tmp_path / "previous.json"
    assert (
        benchmark_history.main(
            [
                "--current",
                str(first),
                "--history",
                str(previous),
                "--summary",
                str(tmp_path / "first.md"),
            ]
        )
        == 0
    )
    second = _report(tmp_path / "second.json", 1.5)
    retained = tmp_path / "retained.json"
    summary = tmp_path / "second.md"

    assert (
        benchmark_history.main(
            [
                "--current",
                str(second),
                "--previous-history",
                str(previous),
                "--history",
                str(retained),
                "--summary",
                str(summary),
                "--tolerance-percent",
                "25",
            ]
        )
        == 1
    )
    assert len(json.loads(retained.read_text(encoding="utf-8"))["runs"]) == 2
    assert "regression" in summary.read_text(encoding="utf-8")


def test_scale_curve_gate_accepts_linear_and_rejects_superlinear() -> None:
    rules = [
        {
            "name": "rows",
            "metrics": [[10, "small"], [100, "large"]],
            "max_exponent": 1.2,
        }
    ]
    linear = {
        "small": Measurement("small", "seconds", 1, "lower"),
        "large": Measurement("large", "seconds", 10, "lower"),
    }
    superlinear = {
        "small": Measurement("small", "seconds", 1, "lower"),
        "large": Measurement("large", "seconds", 100, "lower"),
    }

    assert check_scaling.evaluate(linear, rules)[1] is False
    assert check_scaling.evaluate(superlinear, rules)[1] is True


def test_scale_curve_gate_fails_closed_on_a_missing_point() -> None:
    rules = [
        {
            "name": "rows",
            "metrics": [[10, "small"], [100, "missing"]],
            "max_exponent": 1.2,
        }
    ]
    with pytest.raises(ReportError, match="missing metric"):
        check_scaling.evaluate(
            {"small": Measurement("small", "seconds", 1, "lower")}, rules
        )


def test_soak_runner_writes_a_standard_gated_report(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        soak_runner,
        "run_soak",
        lambda **_kwargs: ([0.1, 0.2, 0.3], 12.0, 0, 0.75),
    )
    output = tmp_path / "soak.json"

    assert soak_runner.main(["--output", str(output)]) == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["metadata"]["profile"] == "soak"
    assert payload["metadata"]["gate_passed"] is True
    assert payload["metadata"]["duration_seconds"] == pytest.approx(0.75)
    assert payload["metadata"]["active_duration_seconds"] == pytest.approx(0.6)
    assert {record["name"] for record in payload["results"]} == {
        "soak_pipeline_latency",
        "soak_rss_growth",
        "soak_fd_growth",
    }


def test_a_regressing_run_is_kept_but_never_becomes_the_baseline(
    tmp_path: Path,
) -> None:
    """The nightly reads the newest history artifact, which may come from a
    run that failed. That run's measurements are evidence, not a new normal:
    the next run must still be compared with the last one that passed."""

    def record(value: float, previous: Path | None, out: Path) -> int:
        args = [
            "--current",
            str(_report(tmp_path / f"{out.stem}-report.json", value)),
            "--history",
            str(out),
            "--summary",
            str(tmp_path / f"{out.stem}.md"),
            "--tolerance-percent",
            "25",
        ]
        if previous is not None:
            args += ["--previous-history", str(previous)]
        return benchmark_history.main(args)

    good, bad, still_bad = (
        tmp_path / n for n in ("good.json", "bad.json", "again.json")
    )
    assert record(1.0, None, good) == 0
    assert record(1.5, good, bad) == 1
    # Against the regressed run, 1.5 would pass. Against the last good run,
    # it is still a 50% regression.
    assert record(1.5, bad, still_bad) == 1

    runs = json.loads(still_bad.read_text(encoding="utf-8"))["runs"]
    assert [run["gate"] for run in runs] == ["passed", "failed", "failed"]
