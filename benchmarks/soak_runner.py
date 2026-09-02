#!/usr/bin/env python3
"""Run one pipeline repeatedly to detect long-duration memory and descriptor leaks."""

from __future__ import annotations

import argparse
import gc
import json
import logging
import math
import platform
import statistics
import time
from importlib.metadata import version
from pathlib import Path

import psutil
from extended_workloads import _config, _ensure_metrics, _standard_path
from generate_test_data import _build_frame

from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import ExecutionStatus


def _nonnegative_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed) or parsed < 0:
        raise argparse.ArgumentTypeError("must be finite and non-negative")
    return parsed


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def _descriptor_count(process: psutil.Process) -> int:
    return process.num_fds() if hasattr(process, "num_fds") else 0


def run_soak(
    *, data_dir: Path, rows: int, duration_seconds: float, min_iterations: int
) -> tuple[list[float], float, int, float]:
    """Return iteration durations, resource growth, and total wall duration."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = _standard_path(rows, data_dir)
    if not path.exists():
        _build_frame(rows, seed=97).write_parquet(path)
    _ensure_metrics()
    config = _config(path)
    executor = PipelineExecutor()
    warmup = executor.execute(config)
    if warmup.status is not ExecutionStatus.SUCCESS:
        raise RuntimeError(f"soak warm-up failed: {warmup.status}")

    gc.collect()
    process = psutil.Process()
    starting_rss = process.memory_info().rss
    starting_fds = _descriptor_count(process)
    max_rss = starting_rss
    max_fds = starting_fds
    durations: list[float] = []
    started = time.perf_counter()
    while (
        len(durations) < min_iterations
        or time.perf_counter() - started < duration_seconds
    ):
        iteration_started = time.perf_counter()
        result = executor.execute(config)
        durations.append(time.perf_counter() - iteration_started)
        if result.status is not ExecutionStatus.SUCCESS or result.metric_count != 7:
            raise RuntimeError("soak pipeline produced an invalid result")
        if len(durations) % 10 == 0:
            gc.collect()
        max_rss = max(max_rss, process.memory_info().rss)
        max_fds = max(max_fds, _descriptor_count(process))
    wall_duration = time.perf_counter() - started
    return (
        durations,
        (max_rss - starting_rss) / (1024 * 1024),
        max_fds - starting_fds,
        wall_duration,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("benchmarks/data"))
    parser.add_argument("--output", type=Path, default=Path("soak_results.json"))
    parser.add_argument("--rows", type=_positive_int, default=100_000)
    parser.add_argument("--duration-seconds", type=_nonnegative_float, default=900)
    parser.add_argument("--min-iterations", type=_positive_int, default=50)
    parser.add_argument("--max-rss-growth-mib", type=_nonnegative_float, default=256)
    parser.add_argument("--max-fd-growth", type=_nonnegative_float, default=2)
    args = parser.parse_args(argv)

    logging.getLogger("heldtospec").setLevel(logging.WARNING)
    durations, rss_growth, fd_growth, wall_duration = run_soak(
        data_dir=args.data_dir,
        rows=args.rows,
        duration_seconds=args.duration_seconds,
        min_iterations=args.min_iterations,
    )
    failed = rss_growth > args.max_rss_growth_mib or fd_growth > args.max_fd_growth
    shared = {"direction": "lower", "iterations": len(durations)}
    report = {
        "schema_version": "1.0",
        "metadata": {
            "profile": "soak",
            "python": platform.python_version(),
            "platform": platform.platform(),
            "polars": version("polars"),
            "heldtospec": version("heldtospec"),
            "rows": args.rows,
            "duration_seconds": wall_duration,
            "active_duration_seconds": sum(durations),
            "gate_passed": not failed,
        },
        "results": [
            {
                "name": "soak_pipeline_latency",
                "unit": "seconds",
                "value": statistics.median(durations),
                "sample": "median",
                **shared,
            },
            {
                "name": "soak_rss_growth",
                "unit": "MiB",
                "value": rss_growth,
                "sample": "maximum_growth",
                "tolerance_percent": 50,
                **shared,
            },
            {
                "name": "soak_fd_growth",
                "unit": "descriptors",
                "value": fd_growth,
                "sample": "maximum_growth",
                **shared,
            },
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"{len(durations)} iterations; median={statistics.median(durations):.4f}s; "
        f"RSS growth={rss_growth:.2f} MiB; descriptor growth={fd_growth}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
