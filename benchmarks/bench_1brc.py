#!/usr/bin/env python3
"""
One Billion Row Challenge (1BRC) Benchmark for Quivra.

This benchmark implements a staged approach:
1. Pure Polars baseline (best-known Python 1BRC implementation)
2. Quivra single metric (row_count)
3. Quivra multiple metrics (min, mean, max aggregations)

The purpose is to measure Quivra's overhead vs raw Polars for data quality
workloads at scale (up to 1 billion rows).

Reference:
    - Original 1BRC: https://github.com/gunnarmorling/1brc
    - Python implementations: https://github.com/ifnesi/1brc
    - Best Python result: Polars ~78s for 1B rows on M1 MacBook Pro

Usage:
    # Run with default 10M rows
    python bench_1brc.py

    # Run with custom row count
    python bench_1brc.py --rows 100_000_000

    # Generate data only
    python bench_1brc.py --rows 10_000_000 --generate-only

    # Skip data generation (use existing file)
    python bench_1brc.py --rows 10_000_000 --skip-generate
"""

from __future__ import annotations

import argparse
import gc
import json
import resource
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Literal

import polars as pl

# Add src to path
sys.path.insert(0, str(Path(__file__).parents[1] / "src"))


# =============================================================================
# 1BRC Data Generation
# =============================================================================

# 413 official 1BRC weather station names (subset for brevity, full list in generate_1b_data.py)
WEATHER_STATIONS = [
    "Abha",
    "Abidjan",
    "Abéché",
    "Accra",
    "Addis Ababa",
    "Adelaide",
    "Aden",
    "Ahvaz",
    "Albuquerque",
    "Alexandra",
    "Alexandria",
    "Algiers",
    "Alice Springs",
    "Almaty",
    "Amsterdam",
    "Anadyr",
    "Anchorage",
    "Andorra la Vella",
    "Ankara",
    "Antananarivo",
    "Antsiranana",
    "Arkhangelsk",
    "Ashgabat",
    "Asmara",
    "Assab",
    "Astana",
    "Athens",
    "Atlanta",
    "Auckland",
    "Austin",
    "Baghdad",
    "Baguio",
    "Baku",
    "Baltimore",
    "Bamako",
    "Bangkok",
    "Bangui",
    "Banjul",
    "Barcelona",
    "Bata",
    "Batumi",
    "Beijing",
    "Beirut",
    "Belgrade",
    "Belize City",
    "Benghazi",
    "Bergen",
    "Berlin",
    "Bilbao",
    "Birao",
    "Bishkek",
    "Bissau",
    "Blantyre",
    "Bloemfontein",
    "Boise",
    "Bordeaux",
    "Bosaso",
    "Boston",
    "Bouaké",
    "Bratislava",
    "Brazzaville",
    "Bridgetown",
    "Brisbane",
    "Brussels",
    "Bucharest",
    "Budapest",
    "Bujumbura",
    "Bulawayo",
    "Burnie",
    "Busan",
    "Cabo San Lucas",
    "Cairns",
    "Cairo",
    "Calgary",
    "Canberra",
    "Cape Town",
    "Changsha",
    "Charlotte",
    "Chengdu",
    "Chicago",
    "Chihuahua",
    "Chittagong",
    "Chișinău",
    "Christchurch",
    "City of San Marino",
    "Colombo",
    "Columbus",
    "Conakry",
    "Copenhagen",
    "Cotonou",
    "Cracow",
    "Da Lat",
    "Da Nang",
    "Dakar",
    "Dallas",
    "Damascus",
    "Dampier",
    "Dar es Salaam",
    "Darwin",
    "Denpasar",
    "Denver",
    "Detroit",
    "Dhaka",
    "Dikson",
    "Dili",
    "Djibouti",
    "Dodoma",
    "Dolisie",
    "Douala",
    "Dubai",
    "Dublin",
    "Dunedin",
    "Durban",
    "Dushanbe",
    "Edinburgh",
    "Edmonton",
    "El Paso",
    "Entebbe",
    "Erbil",
    "Erzurum",
    "Fairbanks",
    "Fianarantsoa",
    "Frankfurt",
    "Freetown",
    "Fresno",
    "Fukuoka",
    "Gaborone",
    "Garissa",
    "Garoua",
    "George Town",
    "Ghanzi",
    "Guadalajara",
    "Guangzhou",
    "Guatemala City",
    "Halifax",
    "Hamburg",
    "Hamilton",
    "Hanoi",
    "Harare",
    "Harbin",
    "Hargeisa",
    "Hat Yai",
    "Havana",
    "Helsinki",
    "Heraklion",
    "Hiroshima",
    "Ho Chi Minh City",
    "Hobart",
    "Hong Kong",
    "Honiara",
    "Honolulu",
    "Houston",
    "Hyderabad",
    "Ibadan",
    "Indianapolis",
    "Iqaluit",
    "Irkutsk",
    "Istanbul",
    "İzmir",
    "Jacksonville",
    "Jakarta",
    "Jayapura",
    "Jerusalem",
    "Johannesburg",
    "Jos",
    "Kabul",
    "Kaduna",
    "Kampala",
    "Kano",
    "Kansas City",
    "Karachi",
    "Kathmandu",
    "Khartoum",
    "Kiev",
    "Kigali",
    "Kinshasa",
    "Kolkata",
    "Kuala Lumpur",
    "Kumasi",
    "Kunming",
    "Kuwait City",
    "Kyoto",
    "La Paz",
    "Lagos",
    "Lahore",
    "Las Vegas",
    "Leipzig",
    "Libreville",
    "Lima",
    "Lisbon",
    "Ljubljana",
    "Lomé",
    "London",
    "Los Angeles",
    "Louisville",
    "Luanda",
    "Lubumbashi",
    "Lusaka",
    "Luxembourg City",
    "Lyon",
    "Madrid",
    "Mahajanga",
    "Makassar",
    "Makurdi",
    "Malabo",
    "Managua",
    "Manama",
    "Mandalay",
    "Manila",
    "Maputo",
    "Marrakesh",
    "Marseille",
    "Mecca",
    "Medan",
    "Medellín",
    "Melbourne",
    "Memphis",
    "Mexico City",
    "Miami",
    "Milan",
    "Milwaukee",
    "Minneapolis",
    "Minsk",
    "Mogadishu",
    "Monaco",
    "Moncton",
    "Monterrey",
    "Montevideo",
    "Montreal",
    "Moscow",
    "Mumbai",
    "Munich",
    "Murmansk",
    "Muscat",
    "Mwanza",
    "Nairobi",
    "Nanjing",
    "Naples",
    "Nashville",
    "Nassau",
    "N'Djamena",
    "New Delhi",
    "New Orleans",
    "New York City",
    "Niamey",
    "Nicosia",
    "Nouadhibou",
    "Nouakchott",
    "Novosibirsk",
    "Nuku'alofa",
    "Oran",
    "Orlando",
    "Osaka",
    "Oslo",
    "Ottawa",
    "Palembang",
    "Palermo",
    "Palm Springs",
    "Panama City",
    "Paris",
    "Perth",
    "Philadelphia",
    "Phnom Penh",
    "Phoenix",
    "Pittsburgh",
    "Podgorica",
    "Port-au-Prince",
    "Port Moresby",
    "Porto",
    "Prague",
    "Pretoria",
    "Pyongyang",
    "Rabat",
    "Rangpur",
    "Rapid City",
    "Recife",
    "Reykjavik",
    "Riga",
    "Riyadh",
    "Rome",
    "Roseau",
    "Rostov-on-Don",
    "Sacramento",
    "Salt Lake City",
    "San Antonio",
    "San Diego",
    "San Francisco",
    "San Jose",
    "San Salvador",
    "Santiago",
    "Santo Domingo",
    "São Paulo",
    "Seattle",
    "Seoul",
    "Seville",
    "Shanghai",
    "Singapore",
    "Skopje",
    "Sofia",
    "Stockholm",
    "Sydney",
    "Taipei",
    "Tallinn",
    "Tampa",
    "Tashkent",
    "Tbilisi",
    "Tehran",
    "Tel Aviv",
    "Timbuktu",
    "Tokyo",
    "Toronto",
    "Tripoli",
    "Tunis",
    "Ulaanbaatar",
    "Vancouver",
    "Venice",
    "Vienna",
    "Vientiane",
    "Vilnius",
    "Warsaw",
    "Washington D.C.",
    "Wellington",
    "Windhoek",
    "Winnipeg",
    "Wuhan",
    "Xi'an",
    "Yakutsk",
    "Yangon",
    "Zagreb",
    "Zanzibar City",
    "Zürich",
]


def generate_1brc_data(
    n_rows: int,
    output_path: Path,
    separator: str = ";",
    chunk_size: int = 10_000_000,
    seed: int = 42,
) -> None:
    """Generate 1BRC-style benchmark data.

    Format: station_name;temperature
    Temperature range: -99.9 to 99.9 with one decimal place
    """
    import numpy as np

    np.random.seed(seed)
    stations_array = np.array(WEATHER_STATIONS)
    n_stations = len(stations_array)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Generating {n_rows:,} rows of 1BRC data...")
    print(f"Output: {output_path}")
    print(f"Separator: '{separator}'")

    start_time = time.perf_counter()
    rows_written = 0
    first_chunk = True

    while rows_written < n_rows:
        current_chunk_size = min(chunk_size, n_rows - rows_written)

        # Generate random station indices and temperatures
        station_indices = np.random.randint(0, n_stations, size=current_chunk_size)
        temperatures = np.round(
            np.random.uniform(-99.9, 99.9, size=current_chunk_size), 1
        )

        # Create Polars DataFrame
        chunk_df = pl.DataFrame(
            {
                "station_name": stations_array[station_indices],
                "temperature": temperatures,
            }
        )

        if first_chunk:
            chunk_df.write_csv(output_path, separator=separator, include_header=False)
            first_chunk = False
        else:
            with open(output_path, "a") as f:
                chunk_df.write_csv(f, include_header=False, separator=separator)

        rows_written += current_chunk_size

        # Progress update every 10M rows
        if rows_written % 10_000_000 == 0:
            elapsed = time.perf_counter() - start_time
            pct = (rows_written / n_rows) * 100
            rate = rows_written / elapsed if elapsed > 0 else 0
            print(
                f"  Progress: {rows_written:,} / {n_rows:,} ({pct:.1f}%) - {rate:,.0f} rows/sec"
            )

    elapsed = time.perf_counter() - start_time
    file_size = output_path.stat().st_size / (1024 * 1024)
    print(f"Generated {n_rows:,} rows in {elapsed:.1f}s ({file_size:.1f} MB)")


# =============================================================================
# Benchmark Results
# =============================================================================


@dataclass
class BenchmarkResult:
    """Container for benchmark result data."""

    name: str
    rows: int
    time_sec: float
    rows_per_sec: float
    memory_mb: float = 0.0
    result_value: Any = None
    error: str | None = None


# =============================================================================
# Pure Polars Baseline (Best Python 1BRC Implementation)
# =============================================================================


def bench_polars_baseline(file_path: Path, iterations: int = 3) -> BenchmarkResult:
    """
    Run the best-known Python 1BRC implementation using Polars.

    This is the reference implementation that achieves ~78s for 1B rows
    on an M1 MacBook Pro.

    The key optimizations:
    - scan_csv for lazy evaluation
    - streaming=True for memory efficiency
    - Single pass group_by aggregation
    """
    times = []
    result = None
    row_count = 0

    for i in range(iterations):
        gc.collect()

        start = time.perf_counter()

        # Best-known Polars 1BRC implementation
        df = pl.scan_csv(
            file_path,
            separator=";",
            has_header=False,
            new_columns=["station_name", "temperature"],
        )

        grouped = (
            df.group_by("station_name")
            .agg(
                pl.min("temperature").alias("min_temp"),
                pl.mean("temperature").alias("mean_temp"),
                pl.max("temperature").alias("max_temp"),
            )
            .sort("station_name")
            .collect(engine="streaming")
        )

        elapsed = time.perf_counter() - start
        times.append(elapsed)
        result = grouped
        row_count = df.select(pl.len()).collect().item()

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="polars_1brc_baseline",
        rows=row_count,
        time_sec=best_time,
        rows_per_sec=row_count / best_time,
        memory_mb=mem_mb,
        result_value=len(result)
        if result is not None
        else None,  # Number of unique stations
    )


# =============================================================================
# Quivra Single Metric Benchmark
# =============================================================================


def bench_quivra_single_metric(file_path: Path, iterations: int = 3) -> BenchmarkResult:
    """
    Benchmark Quivra with a single metric (row_count).

    This measures Quivra's minimal overhead for data quality validation.
    Note: Since 1BRC data has no header, we load directly with Polars
    and use Quivra's metric system for the computation.
    """
    # Import Quivra components
    import metrics  # Ensure metrics are registered
    from quivra.registry import get_metric_metadata

    times = []
    result = None
    row_count = 0

    for i in range(iterations):
        gc.collect()

        start = time.perf_counter()

        # Load 1BRC data (no header, semicolon separator)
        lf = pl.scan_csv(
            file_path,
            separator=";",
            has_header=False,
            new_columns=["station_name", "temperature"],
        )

        # Execute single metric: row_count
        metric_fn = get_metric_metadata("row_count").callable
        metric_result = metric_fn(lf.select("temperature"))

        elapsed = time.perf_counter() - start
        times.append(elapsed)
        result = (
            metric_result.value if hasattr(metric_result, "value") else metric_result
        )
        row_count = result if isinstance(result, (int, float)) else 0

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="quivra_single_metric",
        rows=int(row_count),
        time_sec=best_time,
        rows_per_sec=row_count / best_time if best_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=result,
    )


# =============================================================================
# Quivra Multiple Metrics Benchmark
# =============================================================================


def bench_quivra_multiple_metrics(
    file_path: Path, iterations: int = 3
) -> BenchmarkResult:
    """
    Benchmark Quivra with multiple metrics (row_count, column_min, column_max, column_mean).

    This measures Quivra's performance with a realistic data quality workload
    that includes the same aggregations as the 1BRC task.
    """
    import metrics
    from quivra.registry import get_metric_metadata

    times = []
    results = {}
    row_count = 0

    metrics_to_run = ["row_count", "column_min", "column_max", "column_mean"]

    for i in range(iterations):
        gc.collect()

        start = time.perf_counter()

        # Load 1BRC data (no header, semicolon separator)
        lf = pl.scan_csv(
            file_path,
            separator=";",
            has_header=False,
            new_columns=["station_name", "temperature"],
        )

        # Execute multiple metrics
        for metric_name in metrics_to_run:
            metric_fn = get_metric_metadata(metric_name).callable
            metric_result = metric_fn(lf.select("temperature"))
            results[metric_name] = (
                metric_result.value
                if hasattr(metric_result, "value")
                else metric_result
            )

        elapsed = time.perf_counter() - start
        times.append(elapsed)
        row_count = results.get("row_count", 0)
        if isinstance(row_count, (int, float)):
            row_count = int(row_count)
        else:
            row_count = 0

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="quivra_multiple_metrics",
        rows=row_count,
        time_sec=best_time,
        rows_per_sec=row_count / best_time if best_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=results,
    )


# =============================================================================
# Quivra Full Pipeline Benchmark (YAML-based)
# =============================================================================


def bench_quivra_full_pipeline(file_path: Path, iterations: int = 3) -> BenchmarkResult:
    """
    Benchmark Quivra's full pipeline execution from YAML config.

    This measures the complete end-to-end overhead including config loading,
    pipeline execution, and result aggregation.

    Note: Creates a temporary headered CSV since Quivra loaders expect headers.
    """
    import tempfile

    import yaml

    from quivra.config import ConfigLoader
    from quivra.pipeline_executor import PipelineExecutor

    # First, create a headered version of the data for Quivra
    headered_path = file_path.parent / f"{file_path.stem}_headered.csv"
    if not headered_path.exists():
        print("    Creating headered file for Quivra pipeline...")
        lf = pl.scan_csv(
            file_path,
            separator=";",
            has_header=False,
            new_columns=["station_name", "temperature"],
        )
        lf.collect().write_csv(headered_path)

    # Create a temporary YAML config
    config_content = {
        "version": "2",
        "sources": [
            {
                "type": "file",
                "path": str(headered_path),
                "alias": "bench_source",
            }
        ],
        "tasks": [
            {
                "name": "1brc_quality_check",
                "source": "bench_source",
                "scope": "each_column",
                "columns": ["temperature"],
                "metrics": ["row_count", "column_min", "column_max", "column_mean"],
            }
        ],
    }

    times = []
    result_count = 0

    for i in range(iterations):
        gc.collect()

        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(config_content, f)
            config_path = f.name

        start = time.perf_counter()

        try:
            # Load config and execute pipeline
            config = ConfigLoader.load(config_path)
            executor = PipelineExecutor(config)
            results = executor.run()
            result_count = len(results) if results else 0
        except Exception as e:
            print(f"Pipeline error: {e}")
            result_count = 0

        elapsed = time.perf_counter() - start
        times.append(elapsed)

        # Cleanup temp file
        Path(config_path).unlink(missing_ok=True)

    best_time = min(times) if times else 0
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    # Get row count separately for reporting
    lf = pl.scan_csv(file_path, separator=";", has_header=False)
    row_count = lf.select(pl.len()).collect().item()

    return BenchmarkResult(
        name="quivra_full_pipeline",
        rows=row_count,
        time_sec=best_time,
        rows_per_sec=row_count / best_time if best_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=result_count,
    )


# =============================================================================
# Main Benchmark Runner
# =============================================================================


def format_number(n: int | float) -> str:
    """Format large number with commas."""
    if isinstance(n, float):
        return f"{n:,.2f}"
    return f"{n:,}"


def print_results(results: list[BenchmarkResult]) -> None:
    """Print benchmark results in a formatted table."""
    print("\n" + "=" * 100)
    print("1BRC BENCHMARK RESULTS")
    print("=" * 100)

    header = f"{'Benchmark':<30} | {'Rows':<15} | {'Time (s)':<12} | {'Rows/sec':<15} | {'Memory (MB)':<12}"
    print(header)
    print("-" * 100)

    for r in results:
        if r.error:
            print(f"{r.name:<30} | ERROR: {r.error}")
        else:
            print(
                f"{r.name:<30} | {format_number(r.rows):<15} | {r.time_sec:<12.3f} | {format_number(r.rows_per_sec):<15} | {r.memory_mb:<12.1f}"
            )

    print("=" * 100)

    # Calculate and print overhead comparison
    if len(results) >= 2:
        baseline = results[0]
        print("\nOVERHEAD ANALYSIS (vs Polars baseline):")
        print("-" * 60)
        for r in results[1:]:
            if not r.error and baseline.time_sec > 0:
                overhead = ((r.time_sec - baseline.time_sec) / baseline.time_sec) * 100
                speed_ratio = (
                    baseline.rows_per_sec / r.rows_per_sec
                    if r.rows_per_sec > 0
                    else float("inf")
                )
                print(
                    f"  {r.name}: {overhead:+.1f}% time overhead ({speed_ratio:.2f}x slower)"
                )


def save_results(results: list[BenchmarkResult], output_path: Path) -> None:
    """Save benchmark results to JSON."""
    data = {
        "benchmark": "1brc",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "results": [
            {
                "name": r.name,
                "rows": r.rows,
                "time_sec": r.time_sec,
                "rows_per_sec": r.rows_per_sec,
                "memory_mb": r.memory_mb,
                "result_value": str(r.result_value)
                if r.result_value is not None
                else None,
                "error": r.error,
            }
            for r in results
        ],
    }
    with open(output_path, "w") as f:
        json.dump(data, f, indent=2)
    print(f"\nResults saved to {output_path}")


def main() -> int:
    """Main entry point for 1BRC benchmark."""
    parser = argparse.ArgumentParser(
        description="One Billion Row Challenge benchmark for Quivra",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python bench_1brc.py --rows 10_000_000
    python bench_1brc.py --rows 100_000_000 --iterations 5
    python bench_1brc.py --generate-only --rows 1_000_000_000
    python bench_1brc.py --skip-generate --rows 10_000_000
        """,
    )

    parser.add_argument(
        "--rows",
        "-n",
        type=lambda x: int(x.replace("_", "").replace(",", "")),
        default=10_000_000,
        help="Number of rows to generate/benchmark (default: 10M)",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        default=Path("benchmarks/data"),
        help="Output directory for data files (default: benchmarks/data)",
    )
    parser.add_argument(
        "--iterations",
        "-i",
        type=int,
        default=3,
        help="Number of iterations per benchmark (default: 3)",
    )
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="Only generate data, don't run benchmarks",
    )
    parser.add_argument(
        "--skip-generate",
        action="store_true",
        help="Skip data generation (use existing file)",
    )
    parser.add_argument(
        "--skip-full-pipeline",
        action="store_true",
        help="Skip the full pipeline benchmark (faster for quick tests)",
    )

    args = parser.parse_args()

    # Data file path
    row_label = (
        f"{args.rows // 1_000_000}M"
        if args.rows >= 1_000_000
        else f"{args.rows // 1_000}K"
    )
    data_path = args.output_dir / f"1brc_{row_label}.csv"
    args.output_dir.mkdir(parents=True, exist_ok=True)

    # Generate data if needed
    if not args.skip_generate:
        if data_path.exists():
            print(f"Data file exists: {data_path}")
            print("Use --skip-generate to reuse, or delete file to regenerate")
        else:
            generate_1brc_data(args.rows, data_path)

    if args.generate_only:
        print("Data generation complete. Skipping benchmarks.")
        return 0

    # Verify data exists
    if not data_path.exists():
        print(f"ERROR: Data file not found: {data_path}")
        print("Run without --skip-generate to create it.")
        return 1

    # Run benchmarks
    print("\n" + "=" * 60)
    print(f"RUNNING 1BRC BENCHMARKS ({args.rows:,} rows)")
    print("=" * 60)

    results = []

    # 1. Pure Polars baseline
    print("\n1. Polars 1BRC Baseline...")
    try:
        result = bench_polars_baseline(data_path, args.iterations)
        results.append(result)
        print(f"   {result.rows_per_sec:,.0f} rows/sec")
    except Exception as e:
        print(f"   ERROR: {e}")
        results.append(
            BenchmarkResult(
                name="polars_1brc_baseline",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # 2. Quivra single metric
    print("\n2. Quivra Single Metric (row_count)...")
    try:
        result = bench_quivra_single_metric(data_path, args.iterations)
        results.append(result)
        print(f"   {result.rows_per_sec:,.0f} rows/sec")
    except Exception as e:
        print(f"   ERROR: {e}")
        results.append(
            BenchmarkResult(
                name="quivra_single_metric",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # 3. Quivra multiple metrics
    print("\n3. Quivra Multiple Metrics (row_count, min, max, mean)...")
    try:
        result = bench_quivra_multiple_metrics(data_path, args.iterations)
        results.append(result)
        print(f"   {result.rows_per_sec:,.0f} rows/sec")
    except Exception as e:
        print(f"   ERROR: {e}")
        results.append(
            BenchmarkResult(
                name="quivra_multiple_metrics",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # 4. Quivra full pipeline (optional)
    if not args.skip_full_pipeline:
        print("\n4. Quivra Full Pipeline (YAML config)...")
        try:
            result = bench_quivra_full_pipeline(data_path, args.iterations)
            results.append(result)
            print(f"   {result.rows_per_sec:,.0f} rows/sec")
        except Exception as e:
            print(f"   ERROR: {e}")
            results.append(
                BenchmarkResult(
                    name="quivra_full_pipeline",
                    rows=args.rows,
                    time_sec=0,
                    rows_per_sec=0,
                    error=str(e),
                )
            )

    # Print and save results
    print_results(results)
    save_results(results, args.output_dir / f"1brc_results_{row_label}.json")

    return 0


if __name__ == "__main__":
    sys.exit(main())
