#!/usr/bin/env python3
"""Benchmark metric batching performance."""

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
):
    print(f"Running {label}...")
    start = time.perf_counter()
    with MemoryTracker() as tracker:
        result = executor.execute(config)
    end = time.perf_counter()

    peak_mem = tracker.stats.peak_memory_mb if tracker.stats else 0.0
    duration = end - start

    print(
        f"{label}: Duration={duration:.4f}s, Peak Mem={peak_mem:.2f}MB, Status={result.status}"
    )
    return duration, peak_mem


def main():
    out_dir = Path("benchmarks/data")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 2 Million rows
    rows = 2_000_000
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
    print(f"{'Mode':<25} | {'Duration (s)':<12} | {'Peak Mem (MB)':<13}")
    print("-" * 60)
    print(f"{'Sequential':<25} | {d_seq:<12.4f} | {m_seq:<13.2f}")
    print(f"{'Batched':<25} | {d_batch:<12.4f} | {m_batch:<13.2f}")
    print("-" * 60)

    improvement = (d_seq - d_batch) / d_seq * 100
    print(f"Speedup: {d_seq / d_batch:.2f}x ({improvement:.2f}% reduction in time)")


if __name__ == "__main__":
    main()
