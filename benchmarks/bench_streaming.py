#!/usr/bin/env python3
"""Measure and gate HeldToSpec streaming memory in isolated worker processes."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any

import polars as pl

from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.pipeline_executor import PipelineExecutor
from heldtospec.results import DegradationMode, ExecutionStatus

REPORT_SCHEMA_VERSION = "1.0"


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def _non_negative_float(value: str) -> float:
    parsed = float(value)
    if parsed < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return parsed


def _ratio(value: str) -> float:
    parsed = float(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return parsed


def ensure_data(rows: int, data_dir: Path) -> Path:
    """Write deterministic input outside the measured worker."""
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / f"streaming_{rows}.parquet"
    if not path.exists():
        sequence = pl.arange(0, rows, eager=True)
        pl.DataFrame(
            {
                "identifier": sequence,
                "bucket": sequence % 101,
                "measurement": sequence.cast(pl.Float64) / 10,
            }
        ).write_parquet(path)
    return path


def _run_worker(path: Path, expected_rows: int) -> None:
    discover_and_load_all_metrics()
    actual_rows = (
        pl.scan_parquet(path).select(pl.len()).collect(engine="streaming").item()
    )
    if actual_rows != expected_rows:
        raise RuntimeError(
            f"streaming input yielded {actual_rows} rows, expected {expected_rows}"
        )
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="streaming_source",
                files=[FileSource(alias="main", path=str(path))],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="streaming_aggregate",
                data_source_name="streaming_source",
                scope="column_global",
                default_metrics=["column_mean", "column_null_percentage"],
            )
        ],
    )
    result = PipelineExecutor(
        mode=DegradationMode.STRICT,
        streaming=True,
    ).execute(config)
    if result.status != ExecutionStatus.SUCCESS:
        raise RuntimeError(f"streaming worker returned {result.status}: {result}")
    record_count = sum(len(task.records) for task in result.tasks)
    if record_count != 6:
        raise RuntimeError(
            f"streaming worker produced {record_count} records, expected 6"
        )
    print(json.dumps({"rows": expected_rows, "records": record_count}))


def measure_peak_rss(path: Path, rows: int) -> tuple[float, float]:
    """Return worker wall time and complete-process peak RSS in MiB."""
    try:
        import psutil
    except ImportError as exc:  # pragma: no cover - nightly installs memory extra
        raise RuntimeError("streaming memory measurement requires psutil") from exc

    process = subprocess.Popen(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--worker-file",
            str(path),
            "--worker-rows",
            str(rows),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    observed = psutil.Process(process.pid)
    started = time.perf_counter()
    peak_rss = 0
    while process.poll() is None:
        try:
            peak_rss = max(peak_rss, observed.memory_info().rss)
            for child in observed.children(recursive=True):
                peak_rss = max(peak_rss, child.memory_info().rss)
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            pass
        time.sleep(0.005)
    stdout, stderr = process.communicate()
    duration = time.perf_counter() - started
    if process.returncode != 0:
        raise RuntimeError(
            f"streaming worker failed with exit {process.returncode}: "
            f"{stderr.strip() or stdout.strip()}"
        )
    return duration, peak_rss / (1024 * 1024)


def evaluate_memory_bound(
    *,
    lower_rows: int,
    upper_rows: int,
    lower_peak_mib: float,
    upper_peak_mib: float,
    max_growth_mib: float,
    max_rss_ratio: float,
) -> dict[str, float | bool]:
    """Evaluate absolute and relative bounds for a scaled-up streaming run."""
    if upper_rows <= lower_rows:
        raise ValueError("upper_rows must be greater than lower_rows")
    growth = upper_peak_mib - lower_peak_mib
    rss_ratio = upper_peak_mib / max(lower_peak_mib, 0.001)
    row_ratio = upper_rows / lower_rows
    return {
        "row_ratio": row_ratio,
        "rss_growth_mib": growth,
        "rss_ratio": rss_ratio,
        "max_growth_mib": max_growth_mib,
        "max_rss_ratio": max_rss_ratio,
        "passed": growth <= max_growth_mib and rss_ratio <= max_rss_ratio,
    }


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lower-rows", type=_positive_int, default=1_000_000)
    parser.add_argument("--upper-rows", type=_positive_int, default=8_000_000)
    parser.add_argument("--max-growth-mib", type=_non_negative_float, default=256.0)
    parser.add_argument("--max-rss-ratio", type=_ratio, default=2.0)
    parser.add_argument("--data-dir", type=Path, default=Path("benchmarks/data"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("streaming_memory_results.json"),
    )
    parser.add_argument("--worker-file", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker-rows", type=_positive_int, help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = create_parser().parse_args(argv)
    if args.worker_file is not None or args.worker_rows is not None:
        if args.worker_file is None or args.worker_rows is None:
            raise SystemExit("--worker-file and --worker-rows must be used together")
        _run_worker(args.worker_file, args.worker_rows)
        return 0

    if args.upper_rows <= args.lower_rows:
        raise SystemExit("--upper-rows must be greater than --lower-rows")
    lower_path = ensure_data(args.lower_rows, args.data_dir)
    upper_path = ensure_data(args.upper_rows, args.data_dir)
    lower_duration, lower_peak = measure_peak_rss(lower_path, args.lower_rows)
    upper_duration, upper_peak = measure_peak_rss(upper_path, args.upper_rows)
    gate = evaluate_memory_bound(
        lower_rows=args.lower_rows,
        upper_rows=args.upper_rows,
        lower_peak_mib=lower_peak,
        upper_peak_mib=upper_peak,
        max_growth_mib=args.max_growth_mib,
        max_rss_ratio=args.max_rss_ratio,
    )
    report: dict[str, Any] = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "metadata": {
            "profile": "streaming",
            "python": platform.python_version(),
            "platform": platform.platform(),
            "polars": version("polars"),
            "heldtospec": version("heldtospec"),
        },
        "measurements": [
            {
                "rows": args.lower_rows,
                "duration_seconds": lower_duration,
                "peak_rss_mib": lower_peak,
            },
            {
                "rows": args.upper_rows,
                "duration_seconds": upper_duration,
                "peak_rss_mib": upper_peak,
            },
        ],
        "results": [
            {
                "name": "streaming_lower_duration",
                "unit": "seconds",
                "value": lower_duration,
                "direction": "lower",
            },
            {
                "name": "streaming_lower_peak_rss",
                "unit": "MiB",
                "value": lower_peak,
                "direction": "lower",
            },
            {
                "name": "streaming_upper_duration",
                "unit": "seconds",
                "value": upper_duration,
                "direction": "lower",
            },
            {
                "name": "streaming_upper_peak_rss",
                "unit": "MiB",
                "value": upper_peak,
                "direction": "lower",
            },
            {
                "name": "streaming_rss_growth",
                "unit": "MiB",
                "value": max(0.0, float(gate["rss_growth_mib"])),
                "direction": "lower",
            },
            {
                "name": "streaming_rss_ratio",
                "unit": "ratio",
                "value": float(gate["rss_ratio"]),
                "direction": "lower",
            },
        ],
        "gate": gate,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
