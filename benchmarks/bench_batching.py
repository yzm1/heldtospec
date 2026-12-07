#!/usr/bin/env python3
"""Benchmark metric batching performance."""

import argparse
import logging
import sys
import time
from pathlib import Path

# Ensure src is in path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from generate_test_data import _build_frame, _write
from memory_utils import MemoryTracker

import heldtospec.metrics as _metrics  # noqa: F401 - registers built-in metrics
from heldtospec.config import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    ParameterizedMetric,
    RootConfig,
)
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import ExecutionStatus

# Silence extensive logging
logging.getLogger("heldtospec").setLevel(logging.ERROR)


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    file_path = out_dir / f"bench_batching_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        df = _build_frame(rows, seed=42)
        _write(df, file_path, fmt)
    return file_path


def run_benchmark_for_config(
    executor: PipelineExecutor, config: RootConfig, label: str
) -> tuple[float, float]:
    print(f"Running {label}...")
    start = time.perf_counter()
    with MemoryTracker() as tracker:
        result = executor.execute(config)
    end = time.perf_counter()

    peak_mem = tracker.stats.peak_memory_mb if tracker.stats else 0.0
    duration = end - start

    print(
        f"{label}: Duration={duration:.4f}s, Proc RSS peak={peak_mem:.2f}MB, Status={result.status}"
    )
    if result.status is not ExecutionStatus.SUCCESS:
        raise RuntimeError(f"{label} failed with status {result.status}")
    return duration, peak_mem


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows",
        type=int,
        default=2_000_000,
        help="Rows in the input (default: 2000000)",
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

    rows = args.rows
    fmt = "parquet"
    path = ensure_data(rows, fmt, out_dir)

    ds_def = DataSourceDefinition(
        name="bench_source", files=[FileSource(path=str(path), alias="main")]
    )

    # Define a task with many compatible metrics
    # Mix of simple aggregations on multiple columns to encourage batching
    value_metrics = [
        "column_mean",
        "column_max",
        "column_min",
        "column_stddev",
        "column_null_percentage",
        ParameterizedMetric(name="column_percentile", parameters={"p": 50}),
        ParameterizedMetric(name="column_percentile", parameters={"p": 90}),
        "column_median",
    ]

    metric_rules = {"value1": value_metrics, "value2": value_metrics}

    task = AnalysisTask(
        name="bench_task",
        dataset="bench_source",
        scope="each_column",
        columns=metric_rules,
        table=["row_count"],
    )

    config = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    # Untimed warm-up so the first measured mode does not also pay for
    # imports, metric discovery, and a cold OS file cache.
    run_benchmark_for_config(PipelineExecutor(), config, "Warm-up (untimed)")

    # 1. Sequential Run
    exec_seq = PipelineExecutor(batch_metrics=False)
    d_seq, m_seq = run_benchmark_for_config(
        exec_seq, config, "Sequential (Batching=False)"
    )

    # 2. Batched Run
    exec_batch = PipelineExecutor(batch_metrics=True)
    d_batch, m_batch = run_benchmark_for_config(
        exec_batch, config, "Batched (Batching=True)"
    )

    print("-" * 60)
    print(f"{'Mode':<25} | {'Duration (s)':<12} | {'Proc RSS peak (MB)':<13}")
    print("-" * 60)
    print(f"{'Sequential':<25} | {d_seq:<12.4f} | {m_seq:<13.2f}")
    print(f"{'Batched':<25} | {d_batch:<12.4f} | {m_batch:<13.2f}")
    print("-" * 60)

    improvement = (d_seq - d_batch) / d_seq * 100
    print(
        f"Sequential / batched time: {d_seq / d_batch:.2f}x "
        f"({improvement:.2f}% change, one run each)"
    )
    print(
        "Proc RSS peak is the whole process's resident memory and includes memory "
        "kept from earlier runs, so it is not a per-mode figure."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
