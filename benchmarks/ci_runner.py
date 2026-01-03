#!/usr/bin/env python3
import json
import sys
import time
from pathlib import Path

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


def bench_load(file_path: Path, iterations: int = 3) -> float:
    times = []
    fs = FileSource(path=str(file_path), alias="bench_source")
    for _ in range(iterations):
        start = time.perf_counter()
        lf = load_source(fs)
        lf.collect()
        end = time.perf_counter()
        times.append(end - start)
    return min(times)


def main():
    out_dir = Path("benchmarks/data")
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []

    # Reduced sizes for CI to be fast
    sizes = [10_000, 100_000]
    formats = ["csv", "parquet"]

    for fmt in formats:
        for rows in sizes:
            file_path = ensure_data(rows, fmt, out_dir)
            duration = bench_load(file_path)

            results.append(
                {
                    "name": f"ingest_{fmt}_{rows}",
                    "unit": "seconds",
                    "value": duration,
                    "extra": f"{rows} rows",
                }
            )
            print(f"ingest_{fmt}_{rows}: {duration:.4f}s")

    with open("benchmark_results.json", "w") as f:
        json.dump(results, f, indent=2)

    print("Benchmark results saved to benchmark_results.json")


if __name__ == "__main__":
    main()
