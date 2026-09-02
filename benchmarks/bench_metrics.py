#!/usr/bin/env python3
"""Metrics benchmark with memory reporting.

Measures metric execution performance with memory tracking.
"""

import sys
import time
from pathlib import Path

import polars as pl

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

# Flat, like every other benchmark and like `benchmarks/README.md` says to
# run them: `python benchmarks/<script>.py` puts this directory on the path
# and not the repository root, so the package form raised
# `ModuleNotFoundError: No module named 'benchmarks'` before it ran a line.
from generate_test_data import _build_frame, _write
from memory_utils import MemoryTracker

import heldtospec.metrics as _metrics  # noqa: F401 - registers built-in metrics
from heldtospec.config import FileSource
from heldtospec.ingest import load_source
from heldtospec.registry import get_metric_metadata


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    file_path = out_dir / f"bench_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        df = _build_frame(rows, seed=42)
        _write(df, file_path, fmt)
    return file_path


def bench_metric(
    metric_name: str, df: pl.LazyFrame, column: str, iterations: int = 5
) -> tuple[float, float]:
    """Benchmark a metric with memory tracking.

    Returns:
        Tuple of (min_duration_seconds, peak_memory_mb)
    """
    # Get the callable directly (it's already an instance wrapped by registry)
    metric_callable = get_metric_metadata(metric_name).callable

    times = []
    peak_memory_mb = 0.0

    for _ in range(iterations):
        with MemoryTracker() as tracker:
            start = time.perf_counter()
            # Pass the specific column slice
            metric_callable(df.select(column))
            end = time.perf_counter()

        times.append(end - start)
        if tracker.stats:
            peak_memory_mb = max(peak_memory_mb, tracker.stats.peak_memory_mb)

    return min(times), peak_memory_mb


def main():
    out_dir = Path("benchmarks/data")
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = 500_000
    fmt = "parquet"
    path = ensure_data(rows, fmt, out_dir)

    # Load data once
    fs = FileSource(path=str(path), alias="bench_source")
    lf = load_source(fs)

    metrics_to_test = [
        ("column_mean", "value1"),
        ("column_max", "value1"),
        ("row_count", "id"),
        ("column_null_percentage", "name"),
    ]

    print(f"Benchmarking metrics on {rows} rows ({fmt})")
    print(f"{'Metric':<25} | {'Column':<10} | {'Time (s)':<10} | {'Peak Mem (MB)':<12}")
    print("-" * 65)

    for metric, col in metrics_to_test:
        try:
            duration, peak_mem = bench_metric(metric, lf, col)
            print(f"{metric:<25} | {col:<10} | {duration:<10.4f} | {peak_mem:<12.2f}")
        except Exception as e:
            print(f"Failed {metric}: {e}")


if __name__ == "__main__":
    main()
