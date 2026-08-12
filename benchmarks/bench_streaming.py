#!/usr/bin/env python3

"""
Benchmark Streaming vs Eager execution for Quivra.
"""

import argparse
import os
import time
from pathlib import Path
from typing import Any

import polars as pl

from quivra.config import AnalysisTask, DataSourceDefinition, MetricSpec
from quivra.evaluator import run_analysis_task

# Try to use memory_utils if available
try:
    from benchmarks.memory_utils import get_peak_memory
except ImportError:

    def get_peak_memory():  # type: ignore
        return 0.0


def generate_large_file(rows: int, path: Path):
    if path.exists():
        print(f"File {path} exists, using it.")
        return

    print(f"Generating {rows} rows to {path}...")
    # Generate in chunks to avoid OOM during generation
    chunk_size = 1_000_000

    # Schema: id (int), group (str), value (float)
    # We want enough groups to make grouping interesting but not unique

    schema = {"id": pl.Int64, "group": pl.Utf8, "value": pl.Float64}

    # First chunk
    mode = "w"
    remaining = rows

    # We generate a CSV for simplicity of streaming demostration (CSV streaming is more impactful than Parquet sometimes)
    # But Parquet is the standard. Let's use Parquet.

    # Actually for 10M rows, eager collect is fine on most machines.
    # We need 100M+ to see real memory pressure.
    # But for a benchmark script in this repo, let's default to 5M rows so it runs fast enough in dev container.

    df = pl.DataFrame(
        {
            "id": pl.arange(0, rows, eager=True),
            "group": (pl.arange(0, rows, eager=True) % 100).cast(pl.Utf8),
            "value": (pl.arange(0, rows, eager=True) * 0.1),
        }
    )
    df.write_parquet(path)
    print("Generation complete.")


def run_benchmark(rows: int, iterations: int):
    data_path = Path(f"benchmarks/data/streaming_{rows}.parquet")
    data_path.parent.mkdir(parents=True, exist_ok=True)
    generate_large_file(rows, data_path)

    # Prepare Task
    task = AnalysisTask(
        name="bench_streaming",
        dataset="ds",
        scope="each_column",  # Simple iteration
        default_metrics=["row_count", "column_mean"],  # aggregate metrics
    )

    # Load LazyFrame
    # We need to mimic what PipelineExecutor does
    lf = pl.scan_parquet(str(data_path))

    # We also need a scope iterator.
    # For 'each_column', it yields 3 columns x 1 slice = 3 slices.
    # To test streaming 'collect', we need a metric that does collect.
    # 'basic_stats' (row_count, mean, etc.) does collect.

    # Let's perform the benchmark
    print(f"\n--- Benchmarking {rows} rows (Iterations: {iterations}) ---\n")

    modes = [(False, "Eager"), (True, "Streaming")]

    results = {}

    for streaming, label in modes:
        times = []
        for i in range(iterations):
            # Re-create iterator for each run
            import quivra.metrics.basic_stats  # noqa: F401
            from quivra.scopes.strategies.registry import get_scope

            strategy = get_scope("each_column")
            # We assume no filters
            iterator = strategy.generate_slices(lf, task, strategy.options_model())

            start_time = time.perf_counter()
            # Run
            list(
                run_analysis_task(
                    task_config=task,
                    input_data_context=lf,
                    scope_iterator=iterator,
                    streaming=streaming,
                )
            )
            end_time = time.perf_counter()
            times.append(end_time - start_time)

        avg_time = sum(times) / len(times)
        results[label] = avg_time
        print(f"{label:<10}: {avg_time:.4f}s avg")

    # Comparison
    eager_t = results["Eager"]
    stream_t = results["Streaming"]
    diff = (eager_t - stream_t) / eager_t * 100
    print(
        f"\nDifference: Streaming is {abs(diff):.1f}% {'faster' if diff > 0 else 'slower'}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=1_000_000)
    parser.add_argument("--iter", type=int, default=3)
    args = parser.parse_args()

    run_benchmark(args.rows, args.iter)
