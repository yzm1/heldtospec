#!/usr/bin/env python3
"""
Benchmark sink_parquet vs write_parquet for memory and speed.
Corresponds to Task 22.17.4.
"""

import argparse
import gc
import os
import shutil
import time
import tracemalloc
from pathlib import Path

import polars as pl

# Try to use memory_utils if available
try:
    from benchmarks.memory_utils import monitor_memory
except ImportError:
    # Minimal fallback
    from contextlib import contextmanager

    @contextmanager
    def monitor_memory():
        tracemalloc.start()
        yield
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        print(f"Peak Memory: {peak / 1024 / 1024:.2f} MB")


def generate_data(rows: int) -> pl.DataFrame:
    print(f"Generating DataFrame with {rows} rows in memory...")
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


def bench_write_parquet(df: pl.DataFrame, path: Path):
    print(f"Running eager write_parquet to {path}...")
    start = time.time()
    with monitor_memory():
        df.write_parquet(path)
    end = time.time()
    print(f"Time (write_parquet): {end - start:.4f}s")
    return end - start


def bench_sink_parquet(df: pl.DataFrame, path: Path):
    print(f"Running lazy sink_parquet to {path}...")
    start = time.time()
    with monitor_memory():
        # Requires converting to lazy first
        df.lazy().sink_parquet(path)
    end = time.time()
    print(f"Time (sink_parquet): {end - start:.4f}s")
    return end - start


def bench_sink_csv(df: pl.DataFrame, path: Path):
    print(f"Running lazy sink_csv to {path}...")
    start = time.time()
    with monitor_memory():
        df.lazy().sink_csv(path)
    end = time.time()
    print(f"Time (sink_csv): {end - start:.4f}s")
    return end - start


def bench_write_csv(df: pl.DataFrame, path: Path):
    print(f"Running eager write_csv to {path}...")
    start = time.time()
    with monitor_memory():
        df.write_csv(path)
    end = time.time()
    print(f"Time (write_csv): {end - start:.4f}s")
    return end - start


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=1_000_000, help="Number of rows")
    parser.add_argument("--out-dir", type=str, default="bench_out", help="Output dir")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(exist_ok=True)

    # 1. Generate Data
    # For fair comparison, we start with an eager DataFrame in memory
    # (In real sink usage, we would often start lazy, but we want to measure the write overhead)
    df = generate_data(args.rows)
    print(f"DataFrame size: {df.estimated_size() / 1024 / 1024:.2f} MB")

    # 2. Benchmark Parquet
    print("\n--- Parquet ---")
    p1 = out_dir / "eager.parquet"
    bench_write_parquet(df, p1)

    gc.collect()
    time.sleep(1)

    p2 = out_dir / "streaming.parquet"
    bench_sink_parquet(df, p2)

    # 3. Benchmark CSV
    print("\n--- CSV ---")
    c1 = out_dir / "eager.csv"
    bench_write_csv(df, c1)

    gc.collect()
    time.sleep(1)

    c2 = out_dir / "streaming.csv"
    bench_sink_csv(df, c2)

    # Cleanup
    shutil.rmtree(out_dir)


if __name__ == "__main__":
    main()
