#!/usr/bin/env python3
"""Run the deterministic benchmark subset and write a versioned JSON report."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path

from generate_test_data import _build_frame, _write

from quivra.config import FileSource
from quivra.ingest import load_source

REPORT_SCHEMA_VERSION = "1.0"


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    """Create deterministic input outside the timed benchmark region."""
    file_path = out_dir / f"bench_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        _write(_build_frame(rows, seed=42), file_path, fmt)
    return file_path


def _collect(file_path: Path, expected_rows: int) -> None:
    frame = load_source(FileSource(path=str(file_path), alias="bench_source"))
    actual_rows = frame.collect().height
    if actual_rows != expected_rows:
        raise RuntimeError(
            f"Benchmark input {file_path} yielded {actual_rows} rows; "
            f"expected {expected_rows}"
        )


def bench_load(
    file_path: Path,
    expected_rows: int,
    *,
    iterations: int,
    warmups: int,
) -> tuple[float, float]:
    """Return median duration and median peak RSS from isolated workers.

    Polars allocates most frame memory in native code, outside Python's
    ``tracemalloc``. Running each sample in a fresh child process lets the
    parent observe the complete resident set and prevents allocations retained
    by one iteration from flattering the next.
    """
    for _ in range(warmups):
        _run_isolated(file_path, expected_rows)

    durations: list[float] = []
    peak_memory: list[float] = []
    for _ in range(iterations):
        duration, peak_rss = _run_isolated(file_path, expected_rows)
        durations.append(duration)
        peak_memory.append(peak_rss)

    return statistics.median(durations), statistics.median(peak_memory)


def _run_isolated(file_path: Path, expected_rows: int) -> tuple[float, float]:
    """Run one workload in a child and return wall time plus peak RSS MiB."""
    try:
        import psutil
    except ImportError as exc:  # pragma: no cover - CI installs the memory extra
        raise RuntimeError("benchmark memory tracking requires psutil") from exc

    command = [
        sys.executable,
        str(Path(__file__).resolve()),
        "--worker-file",
        str(file_path),
        "--worker-rows",
        str(expected_rows),
    ]
    started = time.perf_counter()
    process = subprocess.Popen(
        command,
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
    duration = time.perf_counter() - started
    if process.returncode != 0:
        raise RuntimeError(
            f"benchmark worker failed with exit {process.returncode}: "
            f"{stderr.strip() or stdout.strip()}"
        )
    return duration, peak_rss / (1024 * 1024)


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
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
        default=5,
        help="Measured iterations per workload (default: 5)",
    )
    parser.add_argument(
        "--warmups",
        type=int,
        default=1,
        help="Untimed warm-up iterations per workload (default: 1)",
    )
    parser.add_argument("--worker-file", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker-rows", type=_positive_int, help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    if args.worker_file is not None or args.worker_rows is not None:
        if args.worker_file is None or args.worker_rows is None:
            raise SystemExit("--worker-file and --worker-rows must be used together")
        _collect(args.worker_file, args.worker_rows)
        return 0
    if args.warmups < 0:
        raise SystemExit("--warmups cannot be negative")

    args.data_dir.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, object]] = []
    print(f"{'Benchmark':<30} | {'Median (s)':<12} | {'Peak Mem (MB)':<13}")
    print("-" * 64)

    for fmt in ("csv", "parquet"):
        for rows in (10_000, 100_000):
            file_path = ensure_data(rows, fmt, args.data_dir)
            duration, peak_memory = bench_load(
                file_path,
                rows,
                iterations=args.iterations,
                warmups=args.warmups,
            )
            name = f"ingest_{fmt}_{rows}"
            records.extend(
                [
                    {
                        "name": name,
                        "unit": "seconds",
                        "value": duration,
                        "direction": "lower",
                        "sample": "median",
                        "iterations": args.iterations,
                    },
                    {
                        "name": f"{name}_memory",
                        "unit": "MiB",
                        "value": peak_memory,
                        "direction": "lower",
                        "sample": "median_peak",
                        "iterations": args.iterations,
                    },
                ]
            )
            print(f"{name:<30} | {duration:<12.4f} | {peak_memory:<13.2f}")

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "metadata": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "polars": version("polars"),
            "quivra": version("quivra"),
            "warmups": args.warmups,
        },
        "results": records,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"\nBenchmark results saved to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
