#!/usr/bin/env python3
"""
Benchmark for Glob Loading vs Sequential Loading.

This benchmark compares the performance of loading multiple files using a glob pattern
versus explicitly iterating and concatenating them. This tests Phase 22.16 optimizations.
"""

from __future__ import annotations

import shutil
import tempfile
import time
from contextlib import suppress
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


def bench_native_glob(glob_pattern: str) -> float:
    start_time = time.perf_counter()
    lf = pl.scan_parquet(glob_pattern)
    _ = lf.collect_schema()
    end_time = time.perf_counter()
    return end_time - start_time


def bench_native_sequential(files: list[str]) -> float:
    start_time = time.perf_counter()
    lfs = [pl.scan_parquet(f) for f in files]
    lf = pl.concat(lfs)
    _ = lf.collect_schema()
    end_time = time.perf_counter()
    return end_time - start_time


def bench_heldtospec_ingest(glob_pattern: str) -> float:
    start_time = time.perf_counter()
    # Corrected: Added alias, removed format
    source = FileSource(alias="bench_source", path=glob_pattern)
    lf = load_source(source)
    _ = lf.collect_schema()
    end_time = time.perf_counter()
    return end_time - start_time


def main():
    # Setup
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        data_dir = tmp_path / "glob_data"

        # Scenario 1: 50 files, 10k rows each (500k total)
        generate_multi_file_dataset(data_dir, num_files=50, rows_per_file=10_000)

        glob_pattern = str(data_dir / "*.parquet")
        files = sorted([str(p) for p in data_dir.glob("*.parquet")])

        print("\n--- Benchmark Results (50 files, 500k rows total) ---")

        # Native Glob
        t_glob = bench_native_glob(glob_pattern)
        print(f"Polars Native Glob:   {t_glob:.6f} s")

        # Native Sequential
        t_seq = bench_native_sequential(files)
        print(f"Polars Sequential:    {t_seq:.6f} s")

        # HeldToSpec Ingest (Warmup)
        with suppress(Exception):
            _ = bench_heldtospec_ingest(glob_pattern)

        # HeldToSpec Ingest (Measured)
        t_heldtospec = bench_heldtospec_ingest(glob_pattern)
        print(f"HeldToSpec Ingest (Glob): {t_heldtospec:.6f} s (Warm)")

        speedup = t_seq / t_glob if t_glob > 0 else 0
        print(f"Speedup (Glob vs Seq): {speedup:.2f}x")

        if t_heldtospec > t_seq:
            print(
                "WARNING: HeldToSpec Ingest is slower than sequential concat! Check optimization."
            )
        elif abs(t_heldtospec - t_glob) < 0.1 or t_heldtospec < t_seq:
            print("SUCCESS: HeldToSpec Ingest performance matches valid glob usage.")

        # Scenario 2: 200 files (Larger metadata overhead)
        shutil.rmtree(data_dir)

        print("\n--- Benchmark Results (200 files, 200k rows total) ---")
        generate_multi_file_dataset(data_dir, num_files=200, rows_per_file=1000)

        glob_pattern = str(data_dir / "*.parquet")
        files = sorted([str(p) for p in data_dir.glob("*.parquet")])

        t_glob = bench_native_glob(glob_pattern)
        print(f"Polars Native Glob:   {t_glob:.6f} s")

        t_seq = bench_native_sequential(files)
        print(f"Polars Sequential:    {t_seq:.6f} s")

        t_heldtospec = bench_heldtospec_ingest(glob_pattern)
        print(f"HeldToSpec Ingest (Glob): {t_heldtospec:.6f} s")

        speedup = t_seq / t_glob if t_glob > 0 else 0
        print(f"Speedup (Glob vs Seq): {speedup:.2f}x")


if __name__ == "__main__":
    main()
