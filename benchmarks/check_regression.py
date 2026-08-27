#!/usr/bin/env python3
"""Compare a benchmark report with a baseline and fail on regressions."""

from __future__ import annotations

import argparse
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SUPPORTED_SCHEMA_VERSION = "1.0"
SUPPORTED_DIRECTIONS = {"lower", "higher"}


class ReportError(ValueError):
    """Raised when a benchmark report cannot be compared safely."""


@dataclass(frozen=True)
class Measurement:
    name: str
    unit: str
    value: float
    direction: str
    tolerance_percent: float | None = None


def load_report(path: Path) -> dict[str, Measurement]:
    """Load and validate a versioned benchmark report."""
    if not path.is_file():
        raise ReportError(f"benchmark report not found: {path}")

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportError(f"cannot read benchmark report {path}: {exc}") from exc

    return parse_report(payload, source=str(path))


def parse_report(payload: object, *, source: str) -> dict[str, Measurement]:
    """Validate an already-decoded report and return its measurements."""

    if not isinstance(payload, dict):
        raise ReportError(f"{source}: root must be an object")
    if payload.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
        raise ReportError(
            f"{source}: schema_version must be {SUPPORTED_SCHEMA_VERSION!r}"
        )
    records = payload.get("results")
    if not isinstance(records, list) or not records:
        raise ReportError(f"{source}: results must be a non-empty list")

    measurements: dict[str, Measurement] = {}
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ReportError(f"{source}: results[{index}] must be an object")
        measurement = _parse_measurement(source, index, record)
        if measurement.name in measurements:
            raise ReportError(f"{source}: duplicate metric {measurement.name!r}")
        measurements[measurement.name] = measurement
    return measurements


def _parse_measurement(source: str, index: int, record: dict[str, Any]) -> Measurement:
    location = f"{source}: results[{index}]"
    name = record.get("name")
    unit = record.get("unit")
    direction = record.get("direction")
    value = record.get("value")
    tolerance = record.get("tolerance_percent")

    if not isinstance(name, str) or not name:
        raise ReportError(f"{location}.name must be a non-empty string")
    if not isinstance(unit, str) or not unit:
        raise ReportError(f"{location}.unit must be a non-empty string")
    if direction not in SUPPORTED_DIRECTIONS:
        raise ReportError(
            f"{location}.direction must be one of {sorted(SUPPORTED_DIRECTIONS)}"
        )
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReportError(f"{location}.value must be numeric")
    numeric_value = float(value)
    if not math.isfinite(numeric_value) or numeric_value < 0:
        raise ReportError(f"{location}.value must be finite and non-negative")
    if tolerance is not None:
        if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)):
            raise ReportError(f"{location}.tolerance_percent must be numeric")
        tolerance = float(tolerance)
        if not math.isfinite(tolerance) or tolerance < 0:
            raise ReportError(
                f"{location}.tolerance_percent must be finite and non-negative"
            )

    return Measurement(name, unit, numeric_value, direction, tolerance)


def compare_reports(
    current: dict[str, Measurement],
    baseline: dict[str, Measurement],
    *,
    default_tolerance_percent: float,
) -> tuple[list[str], bool]:
    """Return human-readable comparisons and whether any gate failed."""
    messages: list[str] = []
    failed = False

    for name, expected in baseline.items():
        observed = current.get(name)
        if observed is None:
            messages.append(f"MISSING: {name} is present in the baseline only")
            failed = True
            continue
        if observed.unit != expected.unit:
            messages.append(
                f"INVALID: {name} changed unit from {expected.unit!r} "
                f"to {observed.unit!r}"
            )
            failed = True
            continue
        if observed.direction != expected.direction:
            messages.append(
                f"INVALID: {name} changed direction from {expected.direction!r} "
                f"to {observed.direction!r}"
            )
            failed = True
            continue

        tolerance = (
            expected.tolerance_percent
            if expected.tolerance_percent is not None
            else default_tolerance_percent
        )
        regression_percent = _regression_percent(observed, expected)
        status = "REGRESSION" if regression_percent > tolerance else "OK"
        messages.append(
            f"{status}: {name}={observed.value:.6g} {observed.unit} "
            f"(baseline={expected.value:.6g}, change={regression_percent:+.2f}%, "
            f"limit={tolerance:.2f}%)"
        )
        failed = failed or status == "REGRESSION"

    for name in sorted(current.keys() - baseline.keys()):
        messages.append(f"NEW: {name} has no baseline yet")
    return messages, failed


def _regression_percent(observed: Measurement, expected: Measurement) -> float:
    if expected.value == 0:
        if observed.value == 0:
            return 0.0
        return math.inf if expected.direction == "lower" else -math.inf
    if expected.direction == "lower":
        return (observed.value / expected.value - 1.0) * 100.0
    return (
        (expected.value / observed.value - 1.0) * 100.0 if observed.value else math.inf
    )


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--current",
        type=Path,
        default=Path("benchmark_results.json"),
        help="Current report (default: benchmark_results.json)",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=Path("benchmarks/benchmark_baseline.json"),
        help="Baseline report (default: benchmarks/benchmark_baseline.json)",
    )
    parser.add_argument(
        "--tolerance-percent",
        type=float,
        default=10.0,
        help="Default allowed regression percentage (default: 10)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    if not math.isfinite(args.tolerance_percent) or args.tolerance_percent < 0:
        raise SystemExit("--tolerance-percent must be finite and non-negative")

    try:
        current = load_report(args.current)
        baseline = load_report(args.baseline)
        messages, failed = compare_reports(
            current,
            baseline,
            default_tolerance_percent=args.tolerance_percent,
        )
    except ReportError as exc:
        print(f"ERROR: {exc}")
        return 2

    print("\n".join(messages))
    if failed:
        print("Benchmark regression gate failed.")
        return 1
    print("No benchmark regressions detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
