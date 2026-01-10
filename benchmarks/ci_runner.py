#!/usr/bin/env python3
"""CI benchmark runner with memory reporting.

Runs standardized benchmarks and outputs results in JSON format
for tracking performance regressions across commits.
"""

import json
import sys
import time
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from generate_test_data import _build_frame, _write
from memory_utils import MemoryTracker, format_memory_value

from quivra.config import FileSource
from quivra.ingest import load_source


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    file_path = out_dir / f"bench_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        df = _build_frame(rows, seed=42)
        _write(df, file_path, fmt)
    return file_path


def bench_load(file_path: Path, iterations: int = 3) -> tuple[float, float]:
    """Benchmark file loading with memory tracking.

    Returns:
        Tuple of (min_duration_seconds, peak_memory_mb)
    """
    times = []
    peak_memory_mb = 0.0
    fs = FileSource(path=str(file_path), alias="bench_source")

    for _ in range(iterations):
        with MemoryTracker() as tracker:
            start = time.perf_counter()
            lf = load_source(fs)
            lf.collect()
            end = time.perf_counter()

        times.append(end - start)
        if tracker.stats:
            peak_memory_mb = max(peak_memory_mb, tracker.stats.peak_memory_mb)

    return min(times), peak_memory_mb


def main():
    out_dir = Path("benchmarks/data")
    out_dir.mkdir(parents=True, exist_ok=True)

    results = []

    # Reduced sizes for CI to be fast
    sizes = [10_000, 100_000]
    formats = ["csv", "parquet"]

    print(f"{'Benchmark':<25} | {'Time (s)':<10} | {'Peak Mem (MB)':<12}")
    print("-" * 55)

    for fmt in formats:
        for rows in sizes:
            file_path = ensure_data(rows, fmt, out_dir)
            duration, peak_mem = bench_load(file_path)

            benchmark_name = f"ingest_{fmt}_{rows}"

            results.append(
                {
                    "name": benchmark_name,
                    "unit": "seconds",
                    "value": duration,
                    "extra": f"{rows} rows",
                }
            )

            # Add memory as separate metric
            results.append(
                {
                    "name": f"{benchmark_name}_memory",
                    "unit": "MB",
                    "value": peak_mem,
                    "extra": f"{rows} rows peak memory",
                }
            )

            print(f"{benchmark_name:<25} | {duration:<10.4f} | {peak_mem:<12.2f}")

    with open("benchmark_results.json", "w") as f:
        json.dump(results, f, indent=2)

    print("\nBenchmark results saved to benchmark_results.json")


if __name__ == "__main__":
    main()
