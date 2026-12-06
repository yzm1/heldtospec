#!/usr/bin/env python3
"""Ingest benchmark with memory reporting.

Measures file loading performance across different formats and sizes.
"""

import argparse
import statistics
import sys
import time
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from generate_test_data import _build_frame, _write
from memory_utils import MemoryTracker

from heldtospec.config import FileSource
from heldtospec.ingest import load_source


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    file_path = out_dir / f"bench_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        df = _build_frame(rows, seed=42)
        _write(df, file_path, fmt)
    return file_path


def bench_load(file_path: Path, rows: int, iterations: int = 5) -> tuple[float, float]:
    """Benchmark file loading with memory tracking.

    Returns:
        Tuple of (median_duration_seconds, peak_process_rss_mb). The RSS is
        this whole process's, so it includes the interpreter and anything
        retained from earlier loads; it is not a per-file figure.
    """
    times = []
    peak_memory_mb = 0.0
    # Create a FileSource object
    fs = FileSource(path=str(file_path), alias="bench_source")

    for _ in range(iterations):
        with MemoryTracker() as tracker:
            start = time.perf_counter()
            # Measure full load time (lazy scan + collect)
            lf = load_source(fs)
            height = lf.collect().height
            end = time.perf_counter()
        if height != rows:
            raise RuntimeError(
                f"{file_path.name}: loaded {height} rows; expected {rows}"
            )

        times.append(end - start)
        if tracker.stats:
            peak_memory_mb = max(peak_memory_mb, tracker.stats.peak_memory_mb)

    return statistics.median(times), peak_memory_mb


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sizes",
        default="10000,100000,500000,1000000,10000000",
        help="Comma-separated row counts (default: 10000,100000,500000,1000000,10000000)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("benchmarks/data"),
        help="Directory for generated inputs (default: benchmarks/data)",
    )
    args = parser.parse_args()
    out_dir = args.data_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    sizes = [int(size) for size in args.sizes.split(",")]
    formats = ["csv", "parquet"]
    failures = 0

    print(
        f"{'Format':<10} | {'Rows':<10} | {'Median (s)':<10} | {'Rows/s':<12} | {'Proc RSS peak (MB)':<12}"
    )
    print("-" * 75)

    for fmt in formats:
        for rows in sizes:
            try:
                path = ensure_data(rows, fmt, out_dir)
                duration, peak_mem = bench_load(path, rows)
                rows_per_sec = rows / duration
                print(
                    f"{fmt:<10} | {rows:<10} | {duration:<10.4f} | {rows_per_sec:<12.0f} | {peak_mem:<12.2f}"
                )
            except Exception as e:
                import traceback

                traceback.print_exc()
                print(f"Failed {fmt} {rows}: {e}")
                failures += 1

    print(
        "\nProc RSS peak is the whole process's resident memory, including the "
        "interpreter and memory kept from earlier loads."
    )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
