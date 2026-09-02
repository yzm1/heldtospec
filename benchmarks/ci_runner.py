#!/usr/bin/env python3
"""Run deterministic benchmark profiles and write a versioned JSON report."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

from workloads import (
    Workload,
    execute_workload,
    prepare_workload,
    worker_environment,
    workload_by_name,
    workloads_for_profile,
)

REPORT_SCHEMA_VERSION = "1.0"
WORKER_RESULT_PREFIX = "HELDTOSPEC_BENCHMARK_RESULT="


def bench_workload(
    workload: Workload,
    data_dir: Path,
    *,
    iterations: int,
    warmups: int,
) -> tuple[float, float]:
    """Return median duration and median whole-process peak RSS."""
    for _ in range(warmups):
        _run_isolated(workload, data_dir)

    samples = [_run_isolated(workload, data_dir) for _ in range(iterations)]
    return (
        statistics.median(item[0] for item in samples),
        statistics.median(item[1] for item in samples),
    )


def _run_isolated(workload: Workload, data_dir: Path) -> tuple[float, float]:
    """Run one workload in a child and return wall time plus peak RSS MiB."""
    try:
        import psutil
    except ImportError as exc:  # pragma: no cover - CI installs the memory extra
        raise RuntimeError("benchmark memory tracking requires psutil") from exc

    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker-workload",
        workload.name,
        "--data-dir",
        str(data_dir),
    ]
    started = time.perf_counter()
    process = subprocess.Popen(
        command,
        env={**os.environ, "POLARS_MAX_THREADS": "1"},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    observed = psutil.Process(process.pid)
    peak_rss = 0
    while process.poll() is None:
        try:
            peak_rss = max(peak_rss, observed.memory_info().rss)
            for child in observed.children(recursive=True):
                peak_rss = max(peak_rss, child.memory_info().rss)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
        time.sleep(0.005)
    stdout, stderr = process.communicate()
    duration = _worker_duration(stdout, time.perf_counter() - started)
    if process.returncode != 0:
        raise RuntimeError(
            f"benchmark worker {workload.name} failed with exit "
            f"{process.returncode}: {stderr.strip() or stdout.strip()}"
        )
    return duration, peak_rss / (1024 * 1024)


def _worker_duration(stdout: str, wall_duration: float) -> float:
    """Prefer a workload's internal steady-state timer when it provides one."""
    for line in reversed(stdout.splitlines()):
        if not line.startswith(WORKER_RESULT_PREFIX):
            continue
        payload = json.loads(line.removeprefix(WORKER_RESULT_PREFIX))
        duration = float(payload["duration_seconds"])
        if not math.isfinite(duration) or duration < 0:
            raise RuntimeError("benchmark worker returned an invalid duration")
        return duration
    return wall_duration


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        choices=("pr", "nightly", "connectors", "external"),
        default="pr",
        help="Workload profile to run (default: pr)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmark_results.json"),
        help="JSON report path (default: benchmark_results.json)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("benchmarks/data"),
        help="Generated input directory (default: benchmarks/data)",
    )
    parser.add_argument(
        "--iterations",
        type=_positive_int,
        default=3,
        help="Measured iterations per workload (default: 3)",
    )
    parser.add_argument(
        "--warmups",
        type=int,
        default=1,
        help="Untimed warm-up iterations per workload (default: 1)",
    )
    parser.add_argument(
        "--workload",
        action="append",
        help="Run only this workload from the selected profile (repeatable)",
    )
    parser.add_argument("--worker-workload", help=argparse.SUPPRESS)
    return parser


def _records(
    name: str, duration: float, memory: float, iterations: int
) -> list[dict[str, object]]:
    shared = {"direction": "lower", "iterations": iterations}
    return [
        {
            "name": name,
            "unit": "seconds",
            "value": duration,
            "sample": "median",
            **shared,
        },
        {
            "name": f"{name}_memory",
            "unit": "MiB",
            "value": memory,
            "sample": "median_peak",
            **shared,
        },
    ]


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    if args.worker_workload:
        worker_environment()
        duration = execute_workload(
            workload_by_name(args.worker_workload), args.data_dir
        )
        if duration is not None:
            print(
                WORKER_RESULT_PREFIX
                + json.dumps({"duration_seconds": duration}, sort_keys=True)
            )
        return 0
    if args.warmups < 0:
        raise SystemExit("--warmups cannot be negative")

    workloads = workloads_for_profile(args.profile)
    if args.workload:
        requested = set(args.workload)
        available = {workload.name for workload in workloads}
        unknown = sorted(requested - available)
        if unknown:
            raise SystemExit(
                f"workloads do not belong to profile {args.profile!r}: {unknown}"
            )
        workloads = tuple(
            workload for workload in workloads if workload.name in requested
        )
    args.data_dir.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict[str, object]] = []
    print(f"{'Benchmark':<36} | {'Median (s)':<12} | {'Peak Mem (MiB)':<14}")
    print("-" * 70)

    for workload in workloads:
        prepare_workload(workload, args.data_dir)
        duration, memory = bench_workload(
            workload,
            args.data_dir,
            iterations=args.iterations,
            warmups=args.warmups,
        )
        records.extend(_records(workload.name, duration, memory, args.iterations))
        print(f"{workload.name:<36} | {duration:<12.4f} | {memory:<14.2f}")

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "metadata": {
            "profile": args.profile,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "polars": version("polars"),
            "heldtospec": version("heldtospec"),
            "warmups": args.warmups,
        },
        "results": records,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nBenchmark results saved to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
