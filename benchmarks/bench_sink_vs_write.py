#!/usr/bin/env python3
"""
Benchmark sink_parquet vs write_parquet for memory and speed.

Each write runs in a fresh process, so its peak-RSS growth is not inflated or
masked by memory left over from an earlier case.
"""

from __future__ import annotations

import argparse
import gc
import multiprocessing
import shutil
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import polars as pl
from memory_utils import MemoryTracker, check_psutil_available, get_process_memory_mb

CASES: dict[str, Callable[[pl.DataFrame, Path], object]] = {
    "write_parquet": lambda df, path: df.write_parquet(path),
    "sink_parquet": lambda df, path: df.lazy().sink_parquet(path),
    "write_csv": lambda df, path: df.write_csv(path),
    "sink_csv": lambda df, path: df.lazy().sink_csv(path),
}


def generate_data(rows: int) -> pl.DataFrame:
    # Generate random data
    df = pl.DataFrame(
        {
            "id": range(rows),
            "group": [f"grp_{i % 100}" for i in range(rows)],
            "val1": [i * 0.5 for i in range(rows)],
            "val2": [i * 1.5 for i in range(rows)],
        }
    )
    return df


def _measure_case(case: str, rows: int, path: str) -> tuple[float, float, float]:
    """Run one write in this (fresh) process.

    Returns wall time, peak RSS growth over the RSS just before the write
    (MiB), and the in-memory DataFrame size (MiB).
    """
    # For fair comparison, every case starts from the same eager DataFrame in
    # memory; real sink usage would often start lazy.
    df = generate_data(rows)
    gc.collect()
    before = get_process_memory_mb()
    if before is None:
        raise RuntimeError("psutil is required to measure native (Polars) memory")
    with MemoryTracker() as tracker:
        start = time.perf_counter()
        CASES[case](df, Path(path))
        duration = time.perf_counter() - start
    if tracker.stats is None:  # pragma: no cover - context manager invariant
        raise RuntimeError("memory tracker did not produce statistics")
    growth = max(tracker.stats.peak_memory_mb - before, 0.0)
    return duration, growth, df.estimated_size() / 1024 / 1024


def run_case(case: str, rows: int, path: Path) -> tuple[float, float, float]:
    """Run one case in a new spawned process and check what it wrote."""
    context = multiprocessing.get_context("spawn")
    with context.Pool(processes=1) as pool:
        result: tuple[float, float, float] = pool.apply(
            _measure_case, (case, rows, str(path))
        )
    lazy = pl.scan_parquet(path) if path.suffix == ".parquet" else pl.scan_csv(path)
    written = lazy.select(pl.len()).collect().item()
    if written != rows:
        raise RuntimeError(f"{case} wrote {written} rows; expected {rows}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=1_000_000, help="Number of rows")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Parent directory for the temporary output files (default: system temp)",
    )
    args = parser.parse_args()

    if not check_psutil_available():
        raise SystemExit(
            "bench_sink_vs_write.py needs psutil to see Polars' native memory: "
            "python -m pip install psutil"
        )

    if args.out_dir is not None:
        args.out_dir.mkdir(parents=True, exist_ok=True)
    out_dir = Path(tempfile.mkdtemp(prefix="heldtospec-sink-", dir=args.out_dir))
    print(f"Writing {args.rows:,} rows per case; each case runs in a fresh process.")
    print(f"{'Case':<15} | {'Time (s)':<10} | {'Peak RSS growth (MiB)':<22}")
    print("-" * 54)
    try:
        frame_mb = 0.0
        for case in CASES:
            suffix = ".parquet" if case.endswith("parquet") else ".csv"
            duration, growth, frame_mb = run_case(
                case, args.rows, out_dir / f"{case}{suffix}"
            )
            print(f"{case:<15} | {duration:<10.4f} | {growth:<22.2f}")
        print(f"\nIn-memory DataFrame size: {frame_mb:.2f} MiB (held by every case).")
        print("Peak RSS growth is measured from the RSS just before the write.")
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
