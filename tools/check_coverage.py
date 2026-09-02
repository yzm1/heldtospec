#!/usr/bin/env python3
"""Enforce HeldToSpec's overall and core line/branch coverage contract."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

CORE_RUNTIME_FILES = (
    "src/heldtospec/actions.py",
    "src/heldtospec/api.py",
    "src/heldtospec/evaluator.py",
    "src/heldtospec/planning.py",
    "src/heldtospec/pipeline_executor.py",
    "src/heldtospec/results.py",
)


class CoverageReportError(ValueError):
    """The coverage report is absent or structurally invalid."""


def _percentage(covered: int, total: int) -> float:
    return 100.0 if total == 0 else covered * 100.0 / total


def _counts(summary: dict[str, Any], context: str) -> dict[str, int]:
    keys = ("covered_lines", "num_statements", "covered_branches", "num_branches")
    counts: dict[str, int] = {}
    for key in keys:
        value = summary.get(key)
        if not isinstance(value, int) or value < 0:
            raise CoverageReportError(f"{context} has invalid {key}: {value!r}")
        counts[key] = value
    if counts["covered_lines"] > counts["num_statements"]:
        raise CoverageReportError(f"{context} covers more lines than it contains")
    if counts["covered_branches"] > counts["num_branches"]:
        raise CoverageReportError(f"{context} covers more branches than it contains")
    return counts


def evaluate_coverage(
    report: dict[str, Any],
    *,
    core_files: tuple[str, ...] = CORE_RUNTIME_FILES,
    overall_min: float = 80.0,
    core_line_min: float = 90.0,
    core_branch_min: float = 85.0,
) -> tuple[dict[str, float], list[str]]:
    """Return measured percentages and every failed threshold."""
    files = report.get("files")
    totals = report.get("totals")
    metadata = report.get("meta")
    if (
        not isinstance(files, dict)
        or not isinstance(totals, dict)
        or not isinstance(metadata, dict)
    ):
        raise CoverageReportError(
            "report must contain object-valued meta, files, and totals"
        )
    if metadata.get("branch_coverage") is not True:
        raise CoverageReportError(
            "report was not generated with branch coverage enabled"
        )

    overall = _counts(totals, "report totals")
    if overall["num_statements"] == 0:
        raise CoverageReportError("report measures zero statements")
    core = {key: 0 for key in overall}
    for path in core_files:
        entry = files.get(path)
        if not isinstance(entry, dict) or not isinstance(entry.get("summary"), dict):
            raise CoverageReportError(
                f"core runtime file is missing from report: {path}"
            )
        counts = _counts(entry["summary"], path)
        for key, value in counts.items():
            core[key] += value
    if core["num_statements"] == 0:
        raise CoverageReportError("core runtime aggregate measures zero statements")

    metrics = {
        "overall": _percentage(
            overall["covered_lines"] + overall["covered_branches"],
            overall["num_statements"] + overall["num_branches"],
        ),
        "core_line": _percentage(core["covered_lines"], core["num_statements"]),
        "core_branch": _percentage(core["covered_branches"], core["num_branches"]),
    }
    failures = []
    for name, minimum in (
        ("overall", overall_min),
        ("core_line", core_line_min),
        ("core_branch", core_branch_min),
    ):
        if metrics[name] + 1e-12 < minimum:
            failures.append(
                f"{name.replace('_', ' ')} coverage {metrics[name]:.2f}% "
                f"is below {minimum:.2f}%"
            )
    return metrics, failures


def _threshold(value: str) -> float:
    parsed = float(value)
    if not 0 <= parsed <= 100:
        raise argparse.ArgumentTypeError("must be between 0 and 100")
    return parsed


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--overall-min", type=_threshold, default=80.0)
    parser.add_argument("--core-line-min", type=_threshold, default=90.0)
    parser.add_argument("--core-branch-min", type=_threshold, default=85.0)
    parser.add_argument(
        "--core-file",
        action="append",
        dest="core_files",
        help="Override the default core set (repeat for each file)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        metrics, failures = evaluate_coverage(
            report,
            core_files=tuple(args.core_files or CORE_RUNTIME_FILES),
            overall_min=args.overall_min,
            core_line_min=args.core_line_min,
            core_branch_min=args.core_branch_min,
        )
    except (OSError, json.JSONDecodeError, CoverageReportError) as error:
        print(f"coverage report error: {error}")
        return 2

    print(
        "coverage: "
        f"overall={metrics['overall']:.2f}% "
        f"core-line={metrics['core_line']:.2f}% "
        f"core-branch={metrics['core_branch']:.2f}%"
    )
    for failure in failures:
        print(f"coverage gate failed: {failure}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
