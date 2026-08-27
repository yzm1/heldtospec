#!/usr/bin/env python3
"""Fail when benchmark scale curves exceed their allowed complexity exponent."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from check_regression import ReportError, load_report


def fit_exponent(points: list[tuple[float, float]]) -> float:
    """Return the least-squares exponent for y ~= x**exponent."""
    if len(points) < 2 or any(x <= 0 or y <= 0 for x, y in points):
        raise ReportError("scale series needs at least two positive x/y points")
    xs = [math.log(x) for x, _ in points]
    ys = [math.log(y) for _, y in points]
    x_mean = sum(xs) / len(xs)
    y_mean = sum(ys) / len(ys)
    denominator = sum((x - x_mean) ** 2 for x in xs)
    if denominator == 0:
        raise ReportError("scale series x values must not all be equal")
    return (
        sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys, strict=True))
        / denominator
    )


def load_rules(path: Path) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportError(f"cannot read scaling rules {path}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != "1.0":
        raise ReportError(f"{path}: unsupported scaling-rule schema")
    series = payload.get("series")
    if not isinstance(series, list) or not series:
        raise ReportError(f"{path}: series must be a non-empty list")
    return series


def evaluate(
    measurements: dict, rules: list[dict[str, Any]]
) -> tuple[list[tuple[str, float, float, str]], bool]:
    rows: list[tuple[str, float, float, str]] = []
    failed = False
    for index, rule in enumerate(rules):
        try:
            name = rule["name"]
            pairs = rule["metrics"]
            limit = float(rule["max_exponent"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ReportError(f"scaling rule {index} is malformed") from exc
        if not isinstance(name, str) or not isinstance(pairs, list):
            raise ReportError(f"scaling rule {index} is malformed")
        if not math.isfinite(limit) or limit < 0:
            raise ReportError(f"scaling rule {name!r} has an invalid exponent")
        points = []
        for pair in pairs:
            if not isinstance(pair, list) or len(pair) != 2:
                raise ReportError(f"scaling rule {name!r} has a malformed point")
            size, metric_name = pair
            if metric_name not in measurements:
                raise ReportError(
                    f"scaling rule {name!r} is missing metric {metric_name!r}"
                )
            numeric_size = float(size)
            if not math.isfinite(numeric_size):
                raise ReportError(f"scaling rule {name!r} has a non-finite size")
            points.append((numeric_size, measurements[metric_name].value))
        exponent = fit_exponent(points)
        status = "regression" if exponent > limit else "ok"
        failed = failed or status == "regression"
        rows.append((name, exponent, limit, status))
    return rows, failed


def render_summary(rows: list[tuple[str, float, float, str]]) -> str:
    lines = [
        "## Scale-curve gates",
        "",
        "An exponent of 1 is linear; values above each limit fail the nightly gate.",
        "",
        "| Series | Observed exponent | Maximum | Status |",
        "|---|---:|---:|---|",
    ]
    lines.extend(
        f"| {name} | {exponent:.3f} | {limit:.3f} | {status} |"
        for name, exponent, limit, status in rows
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", type=Path, required=True)
    parser.add_argument(
        "--rules",
        type=Path,
        default=Path("benchmarks/scaling_rules.json"),
    )
    parser.add_argument("--summary", type=Path, default=Path("scaling_summary.md"))
    args = parser.parse_args(argv)
    try:
        rows, failed = evaluate(load_report(args.current), load_rules(args.rules))
    except ReportError as exc:
        print(f"ERROR: {exc}")
        return 2
    args.summary.write_text(render_summary(rows), encoding="utf-8")
    print(render_summary(rows), end="")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
