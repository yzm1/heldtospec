#!/usr/bin/env python3
"""Benchmark sampling performance (Random vs Head vs Optimized)."""

import argparse
import logging
import sys
import time
from pathlib import Path

# Ensure src is in path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from generate_test_data import _build_frame, _write
from memory_utils import MemoryTracker

# Register metrics
import heldtospec.metrics as _metrics  # noqa: F401 - registers built-in metrics
from heldtospec.config import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
)
from heldtospec.metrics import table_checks as _table_checks  # noqa: F401
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import ExecutionStatus
from heldtospec.sampling import SamplingConfig, SamplingStrategy

# Silence extensive logging
logging.getLogger("heldtospec").setLevel(logging.ERROR)


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    file_path = out_dir / f"bench_sampling_{rows}.{fmt}"
    if not file_path.exists():
        print(f"Generating {file_path}...", file=sys.stderr)
        df = _build_frame(rows, seed=42)
        _write(df, file_path, fmt)
    return file_path


def run_benchmark_with_sampling(
    executor: PipelineExecutor,
    config: RootConfig,
    sampling_config: SamplingConfig,
    label: str,
    expected_rows: int,
) -> tuple[float, float]:
    print(f"Running {label}...")
    start = time.perf_counter()
    with MemoryTracker() as tracker:
        result = executor.execute(config, sampling_config=sampling_config)
    end = time.perf_counter()

    peak_mem = tracker.stats.peak_memory_mb if tracker.stats else 0.0
    duration = end - start

    # The RSS is sampled in this one process, so it includes the interpreter
    # and any memory still held from earlier strategies: not a per-strategy
    # figure.
    print(
        f"{label}: Duration={duration:.4f}s, "
        f"Proc RSS peak={peak_mem:.2f}MB, Status={result.status}"
    )
    row_counts = [
        record["value"]
        for task_result in result.tasks
        for record in task_result.records
        if record.get("metric") == "row_count"
    ]
    if result.status is not ExecutionStatus.SUCCESS:
        raise RuntimeError(f"{label} failed with status {result.status}: {result}")
    if row_counts != [expected_rows]:
        raise RuntimeError(
            f"{label} returned row_count values {row_counts}; expected [{expected_rows}]"
        )
    return duration, peak_mem


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows",
        type=int,
        default=10_000_000,
        help="Rows in the input; large enough to make sampling visible (default: 10000000)",
    )
    parser.add_argument(
        "--sample-size",
        type=int,
        default=100_000,
        help="Rows kept by the head and random strategies (default: 100000)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("benchmarks/data"),
        help="Directory for generated inputs (default: benchmarks/data)",
    )
    args = parser.parse_args()
    if not 0 < args.sample_size < args.rows:
        parser.error("--sample-size must be positive and smaller than --rows")
    out_dir = args.data_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = args.rows
    fmt = "parquet"
    path = ensure_data(rows, fmt, out_dir)

    ds_def = DataSourceDefinition(
        name="bench_source", files=[FileSource(path=str(path), alias="main")]
    )

    # A table-scoped default metric executes in this task directly. Using the
    # `table` shorthand here would split out a second task and leave this one
    # empty, which historically made the benchmark report PARTIAL as success.
    task = AnalysisTask(
        name="bench_task",
        dataset="bench_source",
        scope="table",
        default_metrics=["row_count"],
    )

    config = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    executor = PipelineExecutor()
    sample_size = args.sample_size

    # Untimed warm-up so the first strategy does not also pay for imports,
    # metric discovery, and a cold OS file cache.
    run_benchmark_with_sampling(
        executor, config, SamplingConfig(enabled=False), "Warm-up (untimed)", rows
    )

    # 1. No Sampling
    run_benchmark_with_sampling(
        executor,
        config,
        SamplingConfig(enabled=False),
        "No Sampling",
        rows,
    )

    # 2. HEAD Sampling (Fastest)
    run_benchmark_with_sampling(
        executor,
        config,
        SamplingConfig(enabled=True, strategy=SamplingStrategy.HEAD, size=sample_size),
        "Head Sampling",
        sample_size,
    )

    # 3. RANDOM Sampling (Optimized)
    run_benchmark_with_sampling(
        executor,
        config,
        SamplingConfig(
            enabled=True, strategy=SamplingStrategy.RANDOM, size=sample_size, seed=42
        ),
        "Random Sampling (Optimized)",
        sample_size,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
