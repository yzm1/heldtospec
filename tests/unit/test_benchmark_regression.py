"""Tests for the blocking benchmark report and comparison contract."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

BENCHMARK_DIR = Path(__file__).resolve().parents[2] / "benchmarks"
sys.path.insert(0, str(BENCHMARK_DIR))
ci_runner = importlib.import_module("ci_runner")
check_regression = importlib.import_module("check_regression")
Measurement = check_regression.Measurement
ReportError = check_regression.ReportError
compare_reports = check_regression.compare_reports
load_report = check_regression.load_report
main = check_regression.main


def _write_report(path: Path, results: list[dict[str, object]]) -> Path:
    path.write_text(
        json.dumps({"schema_version": "1.0", "metadata": {}, "results": results}),
        encoding="utf-8",
    )
    return path


def _record(
    name: str,
    value: float,
    *,
    unit: str = "seconds",
    direction: str = "lower",
    tolerance_percent: float | None = None,
) -> dict[str, object]:
    record: dict[str, object] = {
        "name": name,
        "value": value,
        "unit": unit,
        "direction": direction,
    }
    if tolerance_percent is not None:
        record["tolerance_percent"] = tolerance_percent
    return record


def test_missing_report_fails_closed(tmp_path: Path) -> None:
    with pytest.raises(ReportError, match="not found"):
        load_report(tmp_path / "absent.json")


@pytest.mark.parametrize(
    "payload, message",
    [
        ([], "root must be an object"),
        ({"schema_version": "2.0", "results": []}, "schema_version"),
        ({"schema_version": "1.0", "results": []}, "non-empty list"),
    ],
)
def test_malformed_reports_are_rejected(
    tmp_path: Path, payload: object, message: str
) -> None:
    report = tmp_path / "report.json"
    report.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ReportError, match=message):
        load_report(report)


def test_duplicate_and_nonfinite_measurements_are_rejected(tmp_path: Path) -> None:
    duplicate = _write_report(
        tmp_path / "duplicate.json", [_record("load", 1), _record("load", 2)]
    )
    with pytest.raises(ReportError, match="duplicate metric"):
        load_report(duplicate)

    nonfinite = _write_report(
        tmp_path / "nonfinite.json", [_record("load", float("inf"))]
    )
    with pytest.raises(ReportError, match="finite and non-negative"):
        load_report(nonfinite)


def test_lower_and_higher_directions_detect_only_regressions() -> None:
    baseline = {
        "latency": Measurement("latency", "seconds", 10.0, "lower"),
        "throughput": Measurement("throughput", "rows/s", 100.0, "higher"),
    }
    current = {
        "latency": Measurement("latency", "seconds", 11.1, "lower"),
        "throughput": Measurement("throughput", "rows/s", 89.0, "higher"),
    }

    messages, failed = compare_reports(
        current, baseline, default_tolerance_percent=10.0
    )

    assert failed is True
    assert all(message.startswith("REGRESSION:") for message in messages)


def test_baseline_specific_tolerance_overrides_the_default() -> None:
    baseline = {"latency": Measurement("latency", "seconds", 10.0, "lower", 20.0)}
    current = {"latency": Measurement("latency", "seconds", 11.5, "lower")}

    messages, failed = compare_reports(
        current, baseline, default_tolerance_percent=10.0
    )

    assert failed is False
    assert messages[0].startswith("OK:")
    assert "limit=20.00%" in messages[0]


def test_missing_metrics_and_contract_drift_fail() -> None:
    baseline = {
        "missing": Measurement("missing", "seconds", 1.0, "lower"),
        "changed": Measurement("changed", "seconds", 1.0, "lower"),
    }
    current = {"changed": Measurement("changed", "MiB", 1.0, "lower")}

    messages, failed = compare_reports(
        current, baseline, default_tolerance_percent=10.0
    )

    assert failed is True
    assert any(message.startswith("MISSING:") for message in messages)
    assert any(message.startswith("INVALID:") for message in messages)


def test_command_returns_two_when_baseline_is_missing(tmp_path: Path, capsys) -> None:
    current = _write_report(tmp_path / "current.json", [_record("load", 1.0)])

    exit_code = main(
        [
            "--current",
            str(current),
            "--baseline",
            str(tmp_path / "missing.json"),
        ]
    )

    assert exit_code == 2
    assert "benchmark report not found" in capsys.readouterr().out


def test_command_passes_compatible_reports(tmp_path: Path, capsys) -> None:
    baseline = _write_report(tmp_path / "baseline.json", [_record("load", 1.0)])
    current = _write_report(tmp_path / "current.json", [_record("load", 0.9)])

    exit_code = main(["--current", str(current), "--baseline", str(baseline)])

    assert exit_code == 0
    assert "No benchmark regressions" in capsys.readouterr().out


def test_ci_runner_writes_the_versioned_directional_contract(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(ci_runner, "prepare_workload", lambda workload, out_dir: None)
    monkeypatch.setattr(
        ci_runner,
        "bench_workload",
        lambda workload, data_dir, *, iterations, warmups: (0.25, 3.5),
    )
    output = tmp_path / "report.json"

    exit_code = ci_runner.main(
        [
            "--output",
            str(output),
            "--data-dir",
            str(tmp_path / "data"),
            "--iterations",
            "3",
            "--warmups",
            "0",
        ]
    )

    report = json.loads(output.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert report["schema_version"] == "1.0"
    assert report["metadata"]["profile"] == "pr"
    assert len(report["results"]) == len(ci_runner.workloads_for_profile("pr")) * 2
    assert {record["direction"] for record in report["results"]} == {"lower"}
    assert {record["iterations"] for record in report["results"]} == {3}


def test_ci_runner_can_select_one_workload_from_a_profile(
    tmp_path: Path, monkeypatch
) -> None:
    observed = []
    monkeypatch.setattr(ci_runner, "prepare_workload", lambda workload, _path: None)
    monkeypatch.setattr(
        ci_runner,
        "bench_workload",
        lambda workload, data_dir, *, iterations, warmups: (
            observed.append(workload.name) or 0.1,
            1.0,
        ),
    )

    assert (
        ci_runner.main(
            [
                "--profile",
                "connectors",
                "--workload",
                "connector_sqlite_100000",
                "--output",
                str(tmp_path / "selected.json"),
                "--data-dir",
                str(tmp_path / "data"),
                "--iterations",
                "1",
                "--warmups",
                "0",
            ]
        )
        == 0
    )
    assert observed == ["connector_sqlite_100000"]
