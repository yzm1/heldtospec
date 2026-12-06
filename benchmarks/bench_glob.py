#!/usr/bin/env python3
"""
Benchmark for Glob Loading vs Sequential Loading.

This benchmark compares reading every row of multiple files using a glob pattern
versus explicitly iterating and concatenating them, plus HeldToSpec's glob ingest.
"""

from __future__ import annotations

import argparse
import logging
import shutil
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

import polars as pl

from heldtospec.ingest import load_source

try:
    from heldtospec.config import FileSource
except ImportError:
    from heldtospec.config.models import FileSource


def generate_multi_file_dataset(
    base_dir: Path, num_files: int, rows_per_file: int
) -> None:
    """Generates N Parquet files with R rows each."""
    base_dir.mkdir(parents=True, exist_ok=True)

    print(
        f"Generating {num_files} files with {rows_per_file} rows each in {base_dir}..."
    )

    for i in range(num_files):
        df = pl.DataFrame(
            {
                "id": pl.arange(0, rows_per_file, eager=True) + (i * rows_per_file),
                "value": pl.arange(0, rows_per_file, eager=True) % 100,
                "group": [f"grp_{x % 5}" for x in range(rows_per_file)],
                "payload": ["x" * 50] * rows_per_file,
            }
        )
        out_path = base_dir / f"part_{i:04d}.parquet"
        df.write_parquet(out_path)


def _timed_read(read: Callable[[], pl.LazyFrame], expected_rows: int) -> float:
    """Collect every row and check the count, returning the elapsed time."""
    start_time = time.perf_counter()
    height = read().collect().height
    elapsed = time.perf_counter() - start_time
    if height != expected_rows:
        raise RuntimeError(f"read {height} rows; expected {expected_rows}")
    return elapsed


def _median_read(
    read: Callable[[], pl.LazyFrame], expected_rows: int, iterations: int
) -> float:
    _timed_read(read, expected_rows)  # warm-up: OS file cache, imports
    return statistics.median(
        _timed_read(read, expected_rows) for _ in range(iterations)
    )


def run_scenario(
    data_dir: Path, num_files: int, rows_per_file: int, iterations: int
) -> None:
    total = num_files * rows_per_file
    generate_multi_file_dataset(data_dir, num_files, rows_per_file)
    glob_pattern = str(data_dir / "*.parquet")
    files = sorted(str(p) for p in data_dir.glob("*.parquet"))

    print(
        f"\n--- Full read, median of {iterations} "
        f"({num_files} files, {total:,} rows total) ---"
    )
    t_glob = _median_read(lambda: pl.scan_parquet(glob_pattern), total, iterations)
    print(f"Polars Native Glob:       {t_glob:.6f} s")

    t_seq = _median_read(
        lambda: pl.concat([pl.scan_parquet(f) for f in files]), total, iterations
    )
    print(f"Polars Sequential concat: {t_seq:.6f} s")

    source = FileSource(alias="bench_source", path=glob_pattern)
    t_heldtospec = _median_read(lambda: load_source(source), total, iterations)
    print(f"HeldToSpec Ingest (Glob): {t_heldtospec:.6f} s")

    print(f"Sequential / glob time:   {t_seq / t_glob:.2f}x")
    print(f"HeldToSpec / Polars glob: {t_heldtospec / t_glob:.2f}x")
    shutil.rmtree(data_dir)


def main() -> int:
    logging.getLogger("heldtospec").setLevel(logging.ERROR)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--iterations",
        type=int,
        default=5,
        help="Measured reads per method, after one warm-up (default: 5)",
    )
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be at least 1")

    # HeldToSpec memoises loaded sources by path, so each scenario gets its
    # own directory: reusing one glob for different files would read through
    # the first scenario's cached scan.
    with tempfile.TemporaryDirectory() as tmp_dir:
        run_scenario(
            Path(tmp_dir) / "glob_50",
            num_files=50,
            rows_per_file=10_000,
            iterations=args.iterations,
        )
        # Many small files: larger metadata overhead
        run_scenario(
            Path(tmp_dir) / "glob_200",
            num_files=200,
            rows_per_file=1000,
            iterations=args.iterations,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
