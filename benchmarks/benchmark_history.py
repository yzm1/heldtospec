#!/usr/bin/env python3
"""Append a benchmark report to bounded history and compare it with the prior run."""

from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from check_regression import (
    Measurement,
    ReportError,
    compare_reports,
    load_report,
    parse_report,
)

HISTORY_SCHEMA_VERSION = "1.0"


def _read_json(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportError(f"cannot read benchmark history {path}: {exc}") from exc


def load_history(path: Path) -> list[dict[str, Any]]:
    """Load and validate all retained runs from a history artifact."""
    payload = _read_json(path)
    if not isinstance(payload, dict):
        raise ReportError(f"{path}: history root must be an object")
    if payload.get("schema_version") != HISTORY_SCHEMA_VERSION:
        raise ReportError(
            f"{path}: history schema_version must be {HISTORY_SCHEMA_VERSION!r}"
        )
    runs = payload.get("runs")
    if not isinstance(runs, list):
        raise ReportError(f"{path}: runs must be a list")
    for index, run in enumerate(runs):
        if not isinstance(run, dict):
            raise ReportError(f"{path}: runs[{index}] must be an object")
        parse_report(
            {
                "schema_version": "1.0",
                "results": run.get("results"),
            },
            source=f"{path}: runs[{index}]",
        )
    return runs


def _report_payload(path: Path) -> dict[str, Any]:
    payload = _read_json(path)
    if not isinstance(payload, dict):  # load_report gives the precise diagnostic
        load_report(path)
        raise AssertionError("unreachable")
    load_report(path)
    return payload


def _run_measurements(run: dict[str, Any], source: str) -> dict[str, Measurement]:
    return parse_report(
        {"schema_version": "1.0", "results": run["results"]}, source=source
    )


def _change_percent(current: Measurement, previous: Measurement) -> float:
    if previous.value == 0:
        return 0.0 if current.value == 0 else math.inf
    return (current.value / previous.value - 1.0) * 100.0


def render_summary(
    current: dict[str, Measurement],
    previous: dict[str, Measurement] | None,
    *,
    tolerance_percent: float,
    failed: bool,
) -> str:
    """Render a GitHub-summary-compatible comparison table."""
    lines = ["# Benchmark comparison", ""]
    if previous is None:
        lines.extend(
            [
                "No previous successful run was available; this run starts the history.",
                "",
            ]
        )
    else:
        state = "failed" if failed else "passed"
        lines.extend(
            [
                f"Previous-run regression gate: **{state}** "
                f"(default tolerance {tolerance_percent:.1f}%).",
                "",
                "| Metric | Previous | Current | Change | Status |",
                "|---|---:|---:|---:|---|",
            ]
        )
        for name in sorted(previous):
            before = previous[name]
            after = current.get(name)
            if after is None:
                lines.append(f"| `{name}` | {before.value:.6g} | — | — | missing |")
                continue
            change = _change_percent(after, before)
            tolerance = (
                before.tolerance_percent
                if before.tolerance_percent is not None
                else tolerance_percent
            )
            regression = change if before.direction == "lower" else -change
            status = "regression" if regression > tolerance else "ok"
            change_text = "+∞" if math.isinf(change) else f"{change:+.2f}%"
            lines.append(
                f"| `{name}` | {before.value:.6g} | {after.value:.6g} | "
                f"{change_text} | {status} |"
            )
        for name in sorted(current.keys() - previous.keys()):
            lines.append(f"| `{name}` | — | {current[name].value:.6g} | — | new |")
        lines.append("")
    return "\n".join(lines) + "\n"


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument(
        "--previous-history",
        type=Path,
        help="History artifact from the previous successful run, if available",
    )
    parser.add_argument("--history", type=Path, default=Path("benchmark_history.json"))
    parser.add_argument("--summary", type=Path, default=Path("benchmark_summary.md"))
    parser.add_argument("--tolerance-percent", type=float, default=25.0)
    parser.add_argument("--max-runs", type=int, default=30)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    if not math.isfinite(args.tolerance_percent) or args.tolerance_percent < 0:
        raise SystemExit("--tolerance-percent must be finite and non-negative")
    if args.max_runs < 1:
        raise SystemExit("--max-runs must be at least 1")

    try:
        payload = _report_payload(args.current)
        current = load_report(args.current)
        runs: list[dict[str, Any]] = []
        if args.previous_history and args.previous_history.is_file():
            runs = load_history(args.previous_history)
        # Compare with the newest run that passed its own gate. A regressing
        # run is kept in the history as evidence, but it must not become the
        # baseline: if it did, one bad night would be accepted by the next.
        # Runs recorded before the gate was recorded count as passed.
        passed = [run for run in runs if run.get("gate") != "failed"]
        previous = (
            _run_measurements(passed[-1], "previous benchmark run") if passed else None
        )
        failed = False
        if previous is not None:
            _, failed = compare_reports(
                current,
                previous,
                default_tolerance_percent=args.tolerance_percent,
            )
    except ReportError as exc:
        print(f"ERROR: {exc}")
        return 2

    run = {
        "recorded_at": os.environ.get("BENCHMARK_RECORDED_AT")
        or datetime.now(timezone.utc).isoformat(),
        "commit": os.environ.get("GITHUB_SHA", "local"),
        "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
        "metadata": payload.get("metadata", {}),
        "results": payload["results"],
        "gate": "failed" if failed else "passed",
    }
    retained = (runs + [run])[-args.max_runs :]
    history = {
        "schema_version": HISTORY_SCHEMA_VERSION,
        "profile": payload.get("metadata", {}).get("profile", "unknown"),
        "runs": retained,
    }
    args.history.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.history.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    args.summary.write_text(
        render_summary(
            current,
            previous,
            tolerance_percent=args.tolerance_percent,
            failed=failed,
        ),
        encoding="utf-8",
    )
    print(f"Retained {len(retained)} benchmark run(s) in {args.history}.")
    if failed:
        print("Previous-run benchmark regression gate failed.")
        return 1
    print("Previous-run benchmark comparison passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
