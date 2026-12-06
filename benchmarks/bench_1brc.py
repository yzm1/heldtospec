#!/usr/bin/env python3
"""
One Billion Row Challenge (1BRC) Benchmark for HeldToSpec.

It times, on the same 1BRC-style file:

A. POLARS REFERENCE - the 1BRC computation in plain Polars:
   group_by(station).agg(min, mean, max).sort(). This calls no HeldToSpec code
   and is reported as a reference point, not as a HeldToSpec result.

B. HELDTOSPEC MEASUREMENTS - simpler work through HeldToSpec:
   1. Single metric: row_count via the metric registry
   2. Multiple metrics: global min/mean/max (no grouping)
   3. Full pipeline: YAML config loading and execution (optional)

The B workloads do less work than A, so their times are not a HeldToSpec
versus Polars comparison. Each time is the median of --iterations runs.

Reference:
    - Original 1BRC: https://github.com/gunnarmorling/1brc

Usage:
    # Run with default 10M rows
    python bench_1brc.py

    # Run with custom row count
    python bench_1brc.py --rows 100_000_000

    # Generate data only
    python bench_1brc.py --rows 10_000_000 --generate-only

An existing data file for the requested row count is reused; pass
--force-generate to rebuild it.
"""

from __future__ import annotations

import argparse
import gc
import json
import resource
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
    result_df: pl.DataFrame | None = (
        None  # Store actual result DataFrame for verification
    )
    error: str | None = None


# =============================================================================
# Result Verification (from original 1BRC spec)
# =============================================================================


def check_reference(df: pl.DataFrame) -> tuple[bool, str]:
    """Sanity-check the Polars reference result before reporting its speed."""
    if df.height == 0 or df.height > len(WEATHER_STATIONS):
        return False, f"unexpected station count {df.height}"
    unknown = set(df["station_name"].to_list()) - set(WEATHER_STATIONS)
    if unknown:
        return False, f"unknown stations: {sorted(unknown)[:5]}"
    ordered = df.select(
        (pl.col("min_temp") <= pl.col("mean_temp"))
        & (pl.col("mean_temp") <= pl.col("max_temp"))
    ).to_series()
    if not ordered.all():
        return False, "some station has min > mean or mean > max"
    return True, f"Reference result checked: {df.height} stations, min <= mean <= max"


def format_1brc_output(df: pl.DataFrame) -> str:
    """
    Format results in official 1BRC output format.

    Format: {station1=min/mean/max, station2=min/mean/max, ...}
    """
    lines = []
    for row in df.sort("station_name").iter_rows(named=True):
        lines.append(
            f"{row['station_name']}={row['min_temp']:.1f}/{row['mean_temp']:.1f}/{row['max_temp']:.1f}"
        )
    return "{" + ", ".join(lines) + "}"


# =============================================================================
# Pure Polars Baseline (Best Python 1BRC Implementation)
# =============================================================================


def bench_polars_baseline(file_path: Path, iterations: int = 3) -> BenchmarkResult:
    """
    Run a 1BRC implementation in plain Polars (no HeldToSpec code).

    The key optimizations:
    - scan_csv for lazy evaluation
    - streaming=True for memory efficiency
    - Single pass group_by aggregation
    """
    times = []
    result = None
    row_count = 0

    for _i in range(iterations):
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

    median_time = statistics.median(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="polars_1brc_baseline",
        rows=row_count,
        time_sec=median_time,
        rows_per_sec=row_count / median_time,
        memory_mb=mem_mb,
        result_value=len(result) if result is not None else None,
        result_df=result,  # Store actual DataFrame for verification
    )


# =============================================================================
# OVERHEAD BENCHMARK: HeldToSpec Single Metric
# =============================================================================


def bench_heldtospec_single_metric(
    file_path: Path, iterations: int = 3
) -> BenchmarkResult:
    """
    OVERHEAD BENCHMARK: HeldToSpec with a single metric (row_count).

    This measures HeldToSpec's minimal overhead for simple operations.
    NOTE: This is NOT equivalent to the Polars 1BRC baseline (no grouping).
    """
    # Import HeldToSpec components
    import heldtospec.metrics as _metrics  # noqa: F401 - registers built-in metrics
    from heldtospec.registry import get_metric_metadata

    times = []
    result = None
    row_count = 0

    for _i in range(iterations):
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

    median_time = statistics.median(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="heldtospec_single_metric",
        rows=int(row_count),
        time_sec=median_time,
        rows_per_sec=row_count / median_time if median_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=result,
    )


# =============================================================================
# OVERHEAD BENCHMARK: HeldToSpec Multiple Metrics (no grouping)
# =============================================================================


def bench_heldtospec_multiple_metrics(
    file_path: Path, iterations: int = 3
) -> BenchmarkResult:
    """
    OVERHEAD BENCHMARK: HeldToSpec with multiple metrics (global aggregations).

    Computes global min/mean/max without grouping by station.
    NOTE: This is NOT equivalent to the Polars 1BRC baseline (no group_by).
    """
    import heldtospec.metrics as _metrics  # noqa: F401 - registers built-in metrics
    from heldtospec.registry import get_metric_metadata

    times = []
    results = {}
    row_count = 0

    metrics_to_run = ["row_count", "column_min", "column_max", "column_mean"]

    for _i in range(iterations):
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
        row_count = int(row_count) if isinstance(row_count, (int, float)) else 0

    median_time = statistics.median(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="heldtospec_multiple_metrics",
        rows=row_count,
        time_sec=median_time,
        rows_per_sec=row_count / median_time if median_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=results,
    )


# =============================================================================
# OVERHEAD BENCHMARK: HeldToSpec Full Pipeline (YAML-based)
# =============================================================================


def bench_heldtospec_full_pipeline(
    file_path: Path, iterations: int = 3
) -> BenchmarkResult:
    """
    OVERHEAD BENCHMARK: HeldToSpec's full pipeline execution from YAML config.

    This measures the complete end-to-end overhead including config loading,
    pipeline execution, and result aggregation.

    Note: Creates a temporary headered CSV since HeldToSpec loaders expect headers.
    """
    import shutil
    import tempfile

    import yaml

    from heldtospec.config import ConfigLoader
    from heldtospec.pipeline_executor import PipelineExecutor

    # First, create a headered version of the data for HeldToSpec, in a
    # temporary directory that is removed afterwards.
    scratch = Path(tempfile.mkdtemp(prefix="heldtospec-1brc-"))
    try:
        return _run_full_pipeline(
            file_path, scratch, iterations, ConfigLoader, PipelineExecutor, yaml
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _run_full_pipeline(
    file_path: Path,
    scratch: Path,
    iterations: int,
    config_loader: Any,
    pipeline_executor: Any,
    yaml: Any,
) -> BenchmarkResult:
    headered_path = scratch / f"{file_path.stem}_headered.csv"
    print("    Creating headered file for HeldToSpec pipeline...")
    pl.scan_csv(
        file_path,
        separator=";",
        has_header=False,
        new_columns=["station_name", "temperature"],
    ).collect().write_csv(headered_path)

    # Create a temporary YAML config
    config_content = {
        "version": "0.2",
        "data_sources": [
            {
                "name": "bench_source",
                "files": [{"path": str(headered_path), "alias": "main"}],
            }
        ],
        "analysis_tasks": [
            {
                "name": "1brc_quality_check",
                "dataset": "bench_source",
                "scope": "table",
                "default_metrics": ["row_count"],
                # We simply want a basic check to test IO+Executor overhead
            }
        ],
    }

    times = []
    result_count = 0

    for _i in range(iterations):
        gc.collect()

        config_path = scratch / "pipeline.yaml"
        config_path.write_text(yaml.dump(config_content), encoding="utf-8")

        start = time.perf_counter()

        # Load config and execute pipeline
        config = config_loader().load_configs([config_path])
        run_result = pipeline_executor().execute(config)
        result_count = run_result.metric_count

        elapsed = time.perf_counter() - start
        times.append(elapsed)
        if result_count < 1:
            raise RuntimeError(
                f"pipeline produced no metrics (status {run_result.status})"
            )

    median_time = statistics.median(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    # Get row count separately for reporting
    lf = pl.scan_csv(file_path, separator=";", has_header=False)
    row_count = lf.select(pl.len()).collect().item()

    return BenchmarkResult(
        name="heldtospec_full_pipeline",
        rows=row_count,
        time_sec=median_time,
        rows_per_sec=row_count / median_time if median_time > 0 else 0,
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
    print("1BRC BENCHMARK RESULTS SUMMARY")
    print("=" * 100)

    reference = [r for r in results if r.name == "polars_1brc_baseline"]
    overhead = [r for r in results if r.name != "polars_1brc_baseline"]

    if reference:
        print("\n*** POLARS REFERENCE (plain Polars, no HeldToSpec code) ***")
        header = f"{'Benchmark':<30} | {'Rows':<15} | {'Median (s)':<12} | {'Rows/sec':<15} | {'Max RSS (MB)':<12}"
        print(header)
        print("-" * 100)
        for r in reference:
            if r.error:
                print(f"{r.name:<30} | ERROR: {r.error}")
            else:
                print(
                    f"{r.name:<30} | {format_number(r.rows):<15} | {r.time_sec:<12.3f} | {format_number(r.rows_per_sec):<15} | {r.memory_mb:<12.1f}"
                )

    # Print overhead benchmark results
    if overhead:
        print("\n*** HELDTOSPEC (simpler operations) ***")
        header = f"{'Benchmark':<30} | {'Rows':<15} | {'Median (s)':<12} | {'Rows/sec':<15} | {'Max RSS (MB)':<12}"
        print(header)
        print("-" * 100)
        for r in overhead:
            if r.error:
                print(f"{r.name:<30} | ERROR: {r.error}")
            else:
                print(
                    f"{r.name:<30} | {format_number(r.rows):<15} | {r.time_sec:<12.3f} | {format_number(r.rows_per_sec):<15} | {r.memory_mb:<12.1f}"
                )
        print("\n  Note: These are NOT comparable to Polars 1BRC (different workloads)")

    print(
        "\n  Max RSS is the process high-water mark so far, not a per-benchmark figure."
    )
    print("\n" + "=" * 100)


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


def _check_global_metrics(
    result: BenchmarkResult, rows: int, reference: pl.DataFrame | None
) -> None:
    """Cross-check HeldToSpec's global metrics against the Polars reference."""
    values = result.result_value
    if not isinstance(values, dict) or result.rows != rows:
        raise RuntimeError(f"row_count returned {result.rows}; expected {rows}")
    if reference is None:
        return
    expected = {
        "column_min": reference["min_temp"].min(),
        "column_max": reference["max_temp"].max(),
    }
    for name, value in expected.items():
        if values.get(name) != value:
            raise RuntimeError(
                f"{name} returned {values.get(name)!r}; Polars gave {value!r}"
            )


def main() -> int:
    """Main entry point for 1BRC benchmark."""
    parser = argparse.ArgumentParser(
        description="One Billion Row Challenge benchmark for HeldToSpec",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    python bench_1brc.py --rows 10_000_000
    python bench_1brc.py --rows 100_000_000 --iterations 5
    python bench_1brc.py --generate-only --rows 1_000_000_000
    python bench_1brc.py --force-generate --rows 10_000_000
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
        help="Number of iterations per benchmark; the median is reported (default: 3)",
    )
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="Only generate data, don't run benchmarks",
    )
    parser.add_argument(
        "--force-generate",
        action="store_true",
        help="Force regenerate data even if file exists",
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

    # Generate data if needed (auto-skip if file exists unless --force-generate)
    if data_path.exists() and not args.force_generate:
        file_size_mb = data_path.stat().st_size / (1024 * 1024)
        print(f"✓ Using existing data file: {data_path} ({file_size_mb:.1f} MB)")
        print("  (Use --force-generate to regenerate)")
    elif args.force_generate or not data_path.exists():
        generate_1brc_data(args.rows, data_path)

    if args.generate_only:
        print("Data generation complete. Skipping benchmarks.")
        return 0

    # Verify data exists
    if not data_path.exists():
        print(f"ERROR: Data file not found: {data_path}")
        print("Remove --generate-only to create it, or check the path.")
        return 1

    # Results file path for intermediate saves
    results_path = args.output_dir / f"1brc_results_{row_label}.json"

    # Run benchmarks
    print("\n" + "=" * 80)
    print(f"RUNNING 1BRC BENCHMARKS ({args.rows:,} rows)")
    print("=" * 80)

    overhead_results: list[BenchmarkResult] = []
    actual_1brc_results: list[BenchmarkResult] = []

    # =========================================================================
    # SECTION A: POLARS REFERENCE (no HeldToSpec code)
    # =========================================================================
    print("\n" + "-" * 80)
    print("POLARS REFERENCE (plain Polars 1BRC; not a HeldToSpec measurement)")
    print("-" * 80)

    reference_df: pl.DataFrame | None = None
    print("\nA1. Polars 1BRC (group_by + min/mean/max + sort)...")
    try:
        result = bench_polars_baseline(data_path, args.iterations)
        if result.result_df is None:
            raise RuntimeError("no result DataFrame")
        is_valid, message = check_reference(result.result_df)
        if not is_valid:
            raise RuntimeError(message)
        reference_df = result.result_df
        actual_1brc_results.append(result)
        print(f"    {result.rows_per_sec:,.0f} rows/sec | {result.time_sec:.3f}s")
        print(f"    {message}")
        # Save intermediate results
        save_results(actual_1brc_results + overhead_results, results_path)
        print(f"    [Saved intermediate results to {results_path}]")
    except Exception as e:
        print(f"    ERROR: {e}")
        actual_1brc_results.append(
            BenchmarkResult(
                name="polars_1brc_baseline",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # =========================================================================
    # SECTION B: HELDTOSPEC MEASUREMENTS (simpler work than section A)
    # =========================================================================
    print("\n" + "-" * 80)
    print("HELDTOSPEC MEASUREMENTS (simpler ops; not comparable to section A)")
    print("-" * 80)

    # B1. HeldToSpec single metric (minimal overhead test)
    print("\nB1. HeldToSpec Single Metric (row_count only)...")
    try:
        result = bench_heldtospec_single_metric(data_path, args.iterations)
        if result.rows != args.rows:
            raise RuntimeError(
                f"row_count returned {result.rows}; expected {args.rows}"
            )
        overhead_results.append(result)
        print(f"    {result.rows_per_sec:,.0f} rows/sec | {result.time_sec:.3f}s")
        # Save intermediate results
        save_results(actual_1brc_results + overhead_results, results_path)
        print(f"    [Saved intermediate results to {results_path}]")
    except Exception as e:
        print(f"    ERROR: {e}")
        overhead_results.append(
            BenchmarkResult(
                name="heldtospec_single_metric",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # B2. HeldToSpec multiple metrics (global aggregations, no grouping)
    print("\nB2. HeldToSpec Multiple Metrics (global min/max/mean, NO grouping)...")
    try:
        result = bench_heldtospec_multiple_metrics(data_path, args.iterations)
        _check_global_metrics(result, args.rows, reference_df)
        overhead_results.append(result)
        print(f"    {result.rows_per_sec:,.0f} rows/sec | {result.time_sec:.3f}s")
        # Save intermediate results
        save_results(actual_1brc_results + overhead_results, results_path)
        print(f"    [Saved intermediate results to {results_path}]")
    except Exception as e:
        print(f"    ERROR: {e}")
        overhead_results.append(
            BenchmarkResult(
                name="heldtospec_multiple_metrics",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # B3. HeldToSpec full pipeline (optional - highest overhead)
    if not args.skip_full_pipeline:
        print("\nB3. HeldToSpec Full Pipeline (YAML config + file I/O)...")
        try:
            result = bench_heldtospec_full_pipeline(data_path, args.iterations)
            overhead_results.append(result)
            print(f"    {result.rows_per_sec:,.0f} rows/sec | {result.time_sec:.3f}s")
            # Save intermediate results
            save_results(actual_1brc_results + overhead_results, results_path)
            print(f"    [Saved intermediate results to {results_path}]")
        except Exception as e:
            print(f"    ERROR: {e}")
            overhead_results.append(
                BenchmarkResult(
                    name="heldtospec_full_pipeline",
                    rows=args.rows,
                    time_sec=0,
                    rows_per_sec=0,
                    error=str(e),
                )
            )

    # Combine results for reporting
    results = actual_1brc_results + overhead_results

    # Print and save final results
    print_results(results)
    save_results(results, results_path)
    print(f"\nFinal results saved to {results_path}")

    failed = [r.name for r in results if r.error]
    if failed:
        print(f"\nFailed benchmarks: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
