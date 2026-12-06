#!/usr/bin/env python3
"""
Comprehensive benchmark for all HeldToSpec-supported file formats.
Tests ingest speed at various scales from 10K to 10M rows.
"""

from __future__ import annotations

import argparse
import gc
import json
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import polars as pl

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from workloads import _source_for_format, _write_toml, _write_xlsx, _write_xml

from heldtospec.ingest import clear_file_cache, list_supported_extensions, load_source


@dataclass
class BenchmarkResult:
    format: str
    rows: int
    file_size_mb: float
    load_time_sec: float
    rows_per_sec: float
    mb_per_sec: float
    error: str | None = None


def _build_frame(rows: int, seed: int = 42) -> pl.DataFrame:
    """Generate test data matching benchmark schema."""
    return pl.DataFrame({"id": pl.arange(0, rows, eager=True)}).with_columns(
        [
            (pl.col("id") % 10).cast(pl.Utf8).alias("group"),
            ((pl.col("id") * 37 + seed) % 101).cast(pl.Int64).alias("value1"),
            ((pl.col("id") * 53 + seed) % 211).cast(pl.Int64).alias("value2"),
            (
                pl.when((pl.col("id") % 17) == 0)
                .then(None)
                .otherwise(pl.lit("name_") + pl.col("id").cast(pl.Utf8).str.zfill(6))
                .alias("name")
            ),
            (pl.lit("text_") + pl.col("id").cast(pl.Utf8).str.zfill(6)).alias("text"),
        ]
    )


def _write_format(df: pl.DataFrame, path: Path, fmt: str) -> None:
    """Write DataFrame to a specific format."""
    path.parent.mkdir(parents=True, exist_ok=True)

    if fmt == "csv":
        df.write_csv(path)
    elif fmt == "tsv":
        df.write_csv(path, separator="\t")
    elif fmt in ("parquet", "parq", "pq"):
        df.write_parquet(path)
    elif fmt in ("arrow", "ipc", "feather"):
        df.write_ipc(path)
    elif fmt in ("jsonl", "ndjson"):
        df.write_ndjson(path)
    elif fmt == "xlsx":
        _write_xlsx(df, path)
    elif fmt == "avro":
        try:
            import fastavro

            # Write as JSONL and rename, or use parquet as proxy
            # Polars doesn't have native avro write, use fastavro
            schema = {
                "type": "record",
                "name": "benchmark",
                "fields": [
                    {"name": "id", "type": "long"},
                    {"name": "group", "type": ["null", "string"]},
                    {"name": "value1", "type": "long"},
                    {"name": "value2", "type": "long"},
                    {"name": "name", "type": ["null", "string"]},
                    {"name": "text", "type": "string"},
                ],
            }
            records = df.to_dicts()
            with open(path, "wb") as f:
                fastavro.writer(f, schema, records)
        except ImportError as exc:
            raise ImportError("fastavro required for Avro output") from exc
    elif fmt == "toml":
        # Same writers as the nightly profile: nulls become a
        # scalar placeholder, because TOML has no null and an empty XML
        # element loads as an empty struct.
        _write_toml(df, path)
    elif fmt == "xml":
        _write_xml(df, path)
    else:
        raise ValueError(f"Unsupported format for write: {fmt}")


def ensure_data(rows: int, fmt: str, out_dir: Path) -> Path:
    """Ensure benchmark data exists for given format and row count."""
    ext = fmt if fmt.startswith(".") else f".{fmt}"
    # `formats_` rather than `bench_`: older runs left unreadable XML files
    # under the `bench_` name, and existing files are reused.
    file_path = out_dir / f"formats_{rows}{ext}"

    if not file_path.exists():
        print(f"  Generating {file_path.name}...", end=" ", flush=True)
        start = time.perf_counter()
        df = _build_frame(rows)
        _write_format(df, file_path, fmt)
        elapsed = time.perf_counter() - start
        print(f"done ({elapsed:.1f}s)")
    return file_path


def bench_load(file_path: Path, fmt: str, rows: int, iterations: int = 3) -> float:
    """Benchmark file loading and return the median time."""
    times = []
    fs = _source_for_format(file_path, fmt)

    for _ in range(iterations):
        # Eager loaders (Avro, Excel, XML, TOML) are memoised; without this
        # every iteration after the first would time a cache hit.
        clear_file_cache()
        gc.collect()
        start = time.perf_counter()
        lf = load_source(fs)
        height = lf.collect().height
        end = time.perf_counter()
        if height != rows:
            raise RuntimeError(f"loaded {height} rows; expected {rows}")

        times.append(end - start)

    return statistics.median(times)


def run_benchmarks(
    formats: list[str],
    sizes: list[int],
    out_dir: Path,
    iterations: int = 3,
) -> list[BenchmarkResult]:
    """Run benchmarks for all format/size combinations."""
    results = []

    for fmt in formats:
        print(f"\n=== Format: {fmt.upper()} ===")
        for rows in sizes:
            try:
                path = ensure_data(rows, fmt, out_dir)
                file_size_mb = path.stat().st_size / (1024 * 1024)

                print(
                    f"  Loading {rows:,} rows ({file_size_mb:.1f} MB)...",
                    end=" ",
                    flush=True,
                )
                load_time = bench_load(path, fmt, rows, iterations)
                rows_per_sec = rows / load_time
                mb_per_sec = file_size_mb / load_time

                print(f"{rows_per_sec:,.0f} rows/s, {mb_per_sec:.1f} MB/s")

                results.append(
                    BenchmarkResult(
                        format=fmt,
                        rows=rows,
                        file_size_mb=file_size_mb,
                        load_time_sec=load_time,
                        rows_per_sec=rows_per_sec,
                        mb_per_sec=mb_per_sec,
                    )
                )
            except Exception as e:
                print(f"ERROR: {e}")
                results.append(
                    BenchmarkResult(
                        format=fmt,
                        rows=rows,
                        file_size_mb=0,
                        load_time_sec=0,
                        rows_per_sec=0,
                        mb_per_sec=0,
                        error=str(e),
                    )
                )

    return results


def print_results_table(results: list[BenchmarkResult]) -> None:
    """Print results in a formatted table."""
    print("\n" + "=" * 90)
    print("BENCHMARK RESULTS SUMMARY")
    print("=" * 90)
    print(
        f"{'Format':<10} | {'Rows':<12} | {'Size (MB)':<10} | {'Median (s)':<10} | {'Rows/s':<12} | {'MB/s':<8}"
    )
    print("-" * 90)

    for r in results:
        if r.error:
            print(f"{r.format:<10} | {r.rows:<12,} | {'ERROR':<10} | {r.error[:30]}")
        else:
            print(
                f"{r.format:<10} | {r.rows:<12,} | {r.file_size_mb:<10.2f} | {r.load_time_sec:<10.4f} | {r.rows_per_sec:<12,.0f} | {r.mb_per_sec:<8.1f}"
            )


def save_results_json(results: list[BenchmarkResult], path: Path) -> None:
    """Save results to JSON file."""
    data = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "results": [
            {
                "format": r.format,
                "rows": r.rows,
                "file_size_mb": r.file_size_mb,
                "load_time_sec": r.load_time_sec,
                "rows_per_sec": r.rows_per_sec,
                "mb_per_sec": r.mb_per_sec,
                "error": r.error,
            }
            for r in results
        ],
    }
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"\nResults saved to {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("benchmarks/data"),
        help="Directory for generated inputs and the JSON report (default: benchmarks/data)",
    )
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Use 10,000 rows for every format instead of the full size ladder",
    )
    args = parser.parse_args()
    out_dir = args.data_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Core formats to benchmark (fast formats)
    fast_formats = ["csv", "parquet", "arrow", "jsonl"]

    # Slower formats (smaller sizes only)
    slow_formats = ["tsv", "avro"]

    # Very slow formats (minimal testing)
    very_slow_formats = ["xlsx", "xml", "toml"]

    # Size ranges
    large_sizes = [10_000, 100_000, 1_000_000, 10_000_000]
    medium_sizes = [10_000, 100_000, 500_000]
    small_sizes = [10_000, 50_000]  # For XML/TOML which are very slow
    if args.quick:
        large_sizes = medium_sizes = small_sizes = [10_000]

    all_results = []

    print("=" * 60)
    print("HELDTOSPEC COMPREHENSIVE FILE FORMAT BENCHMARK")
    print("=" * 60)
    print(f"Supported extensions: {list_supported_extensions()}")

    # Fast formats - full scale
    all_results.extend(run_benchmarks(fast_formats, large_sizes, out_dir))

    # Medium formats
    all_results.extend(run_benchmarks(slow_formats, medium_sizes, out_dir))

    # Very slow formats - minimal
    all_results.extend(run_benchmarks(very_slow_formats, small_sizes, out_dir))

    print_results_table(all_results)
    save_results_json(all_results, out_dir / "benchmark_results_all_formats.json")

    failed = [r for r in all_results if r.error]
    if failed:
        print(f"\n{len(failed)} format/size combination(s) failed.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
