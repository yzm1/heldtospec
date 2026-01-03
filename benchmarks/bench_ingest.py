#!/usr/bin/env python3
import sys
import time
from pathlib import Path

import polars as pl

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from generate_test_data import _build_frame, _write

from quivra.config import FileSource
from quivra.ingest import load_source


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    file_path = out_dir / f"bench_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        df = _build_frame(rows, seed=42)
        _write(df, file_path, fmt)
    return file_path


def bench_load(file_path: Path, iterations: int = 5) -> float:
    times = []
    # Create a FileSource object
    fs = FileSource(path=str(file_path), alias="bench_source")

    for _ in range(iterations):
        start = time.perf_counter()
        # Measure full load time (lazy scan + collect)
        lf = load_source(fs)
        lf.collect()
        end = time.perf_counter()
        times.append(end - start)
    return min(times)


def main():
    out_dir = Path("benchmarks/data")
    out_dir.mkdir(parents=True, exist_ok=True)

    sizes = [10_000, 100_000, 500_000, 1_000_000, 10_000_000]
    formats = ["csv", "parquet"]

    print(f"{'Format':<10} | {'Rows':<10} | {'Time (s)':<10} | {'Rows/s':<10}")
    print("-" * 50)

    for fmt in formats:
        for rows in sizes:
            try:
                path = ensure_data(rows, fmt, out_dir)
                duration = bench_load(path)
                rows_per_sec = rows / duration
                print(
                    f"{fmt:<10} | {rows:<10} | {duration:<10.4f} | {rows_per_sec:<10.0f}"
                )
            except Exception as e:
                import traceback

                traceback.print_exc()
                print(f"Failed {fmt} {rows}: {e}")


if __name__ == "__main__":
    main()
