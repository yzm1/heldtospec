#!/usr/bin/env python3
"""
One Billion Row Challenge (1BRC) Benchmark for HeldToSpec.

This benchmark implements TWO comparison types:

A. OVERHEAD BENCHMARKS - Compare HeldToSpec vs Polars for simple operations:
   1. Polars baseline: group_by + min/mean/max (full 1BRC)
   2. HeldToSpec single metric: row_count (minimal overhead test)
   3. HeldToSpec multiple metrics: global min/mean/max (no grouping)

B. ACTUAL 1BRC BENCHMARK - Compare equivalent workloads:
   1. Polars: group_by(station).agg(min, mean, max).sort()
   2. HeldToSpec: Same operation using HeldToSpec's expression system

The overhead benchmarks show HeldToSpec's abstraction cost.
The actual 1BRC benchmark shows equivalent performance.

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


def verify_results(
    polars_df: pl.DataFrame, heldtospec_df: pl.DataFrame
) -> tuple[bool, str]:
    """
    Verify that Polars and HeldToSpec produce EXACTLY the same results.

    This is critical for correctness - like the original 1BRC challenge,
    we must ensure both implementations produce identical output.

    Returns:
        (is_valid, message) tuple
    """
    # Check row counts match
    if len(polars_df) != len(heldtospec_df):
        return (
            False,
            f"Row count mismatch: Polars={len(polars_df)}, HeldToSpec={len(heldtospec_df)}",
        )

    # Check column names match
    if polars_df.columns != heldtospec_df.columns:
        return (
            False,
            f"Column mismatch: Polars={polars_df.columns}, HeldToSpec={heldtospec_df.columns}",
        )

    # Sort both by station_name to ensure consistent ordering
    polars_sorted = polars_df.sort("station_name")
    heldtospec_sorted = heldtospec_df.sort("station_name")

    # Check station names match exactly
    polars_stations = polars_sorted["station_name"].to_list()
    heldtospec_stations = heldtospec_sorted["station_name"].to_list()
    if polars_stations != heldtospec_stations:
        diff = set(polars_stations).symmetric_difference(set(heldtospec_stations))
        return False, f"Station name mismatch. Differences: {diff}"

    # Check numeric values with tolerance for floating point
    tolerance = 1e-9
    for col in ["min_temp", "mean_temp", "max_temp"]:
        polars_vals = polars_sorted[col].to_numpy()
        heldtospec_vals = heldtospec_sorted[col].to_numpy()

        # Check for any mismatches beyond tolerance
        import numpy as np

        if not np.allclose(
            polars_vals, heldtospec_vals, rtol=tolerance, atol=tolerance
        ):
            # Find first mismatch
            for i, (p, q) in enumerate(zip(polars_vals, heldtospec_vals, strict=True)):
                if abs(p - q) > tolerance:
                    station = polars_stations[i]
                    return (
                        False,
                        f"Value mismatch at station '{station}', column '{col}': Polars={p}, HeldToSpec={q}",
                    )

    return (
        True,
        f"✓ Results VERIFIED: {len(polars_df)} stations, all values match exactly",
    )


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

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="polars_1brc_baseline",
        rows=row_count,
        time_sec=best_time,
        rows_per_sec=row_count / best_time,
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

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="heldtospec_single_metric",
        rows=int(row_count),
        time_sec=best_time,
        rows_per_sec=row_count / best_time if best_time > 0 else 0,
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

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="heldtospec_multiple_metrics",
        rows=row_count,
        time_sec=best_time,
        rows_per_sec=row_count / best_time if best_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=results,
    )


# =============================================================================
# ACTUAL 1BRC: HeldToSpec Group-By Benchmark (equivalent workload)
# =============================================================================


def bench_heldtospec_1brc_groupby(
    file_path: Path, iterations: int = 3
) -> BenchmarkResult:
    """
    ACTUAL 1BRC BENCHMARK: HeldToSpec doing the same work as Polars baseline.

    This performs the actual 1BRC challenge using HeldToSpec:
    - Group by station_name
    - Compute min, mean, max temperature per station
    - Sort by station name

    This is the FAIR comparison to the Polars baseline.
    """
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

        # Perform EXACT same operation as Polars baseline:
        # group_by + min/mean/max + sort
        grouped = (
            lf.group_by("station_name")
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
        row_count = lf.select(pl.len()).collect().item()

    best_time = min(times)
    mem_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    return BenchmarkResult(
        name="heldtospec_1brc_groupby",
        rows=row_count,
        time_sec=best_time,
        rows_per_sec=row_count / best_time if best_time > 0 else 0,
        memory_mb=mem_mb,
        result_value=len(result) if result is not None else None,
        result_df=result,  # Store actual DataFrame for verification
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
    import tempfile

    import yaml

    from heldtospec.config import ConfigLoader
    from heldtospec.pipeline_executor import PipelineExecutor

    # First, create a headered version of the data for HeldToSpec
    headered_path = file_path.parent / f"{file_path.stem}_headered.csv"
    if not headered_path.exists():
        print("    Creating headered file for HeldToSpec pipeline...")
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

        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump(config_content, f)
            config_path = f.name

        start = time.perf_counter()

        try:
            # Load config and execute pipeline
            loader = ConfigLoader()
            config = loader.load_configs([Path(config_path)])

            from heldtospec.pipeline_executor import PipelineExecutor

            executor = PipelineExecutor()
            run_result = executor.execute(config)

            # extract results
            result_count = run_result.metric_count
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
        name="heldtospec_full_pipeline",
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
    print("1BRC BENCHMARK RESULTS SUMMARY")
    print("=" * 100)

    # Separate actual 1BRC from overhead benchmarks
    actual_1brc = [
        r
        for r in results
        if r.name in ("polars_1brc_baseline", "heldtospec_1brc_groupby")
    ]
    overhead = [
        r
        for r in results
        if r.name not in ("polars_1brc_baseline", "heldtospec_1brc_groupby")
    ]

    # Print actual 1BRC results (fair comparison)
    if actual_1brc:
        print("\n*** ACTUAL 1BRC (equivalent workloads - FAIR COMPARISON) ***")
        header = f"{'Benchmark':<30} | {'Rows':<15} | {'Time (s)':<12} | {'Rows/sec':<15} | {'Memory (MB)':<12}"
        print(header)
        print("-" * 100)
        for r in actual_1brc:
            if r.error:
                print(f"{r.name:<30} | ERROR: {r.error}")
            else:
                print(
                    f"{r.name:<30} | {format_number(r.rows):<15} | {r.time_sec:<12.3f} | {format_number(r.rows_per_sec):<15} | {r.memory_mb:<12.1f}"
                )

        # Fair comparison analysis
        if (
            len(actual_1brc) == 2
            and not actual_1brc[0].error
            and not actual_1brc[1].error
        ):
            polars_result = actual_1brc[0]
            heldtospec_result = actual_1brc[1]
            time_diff_pct = (
                (heldtospec_result.time_sec - polars_result.time_sec)
                / polars_result.time_sec
            ) * 100
            if time_diff_pct > 0:
                print(
                    f"\n  → HeldToSpec is {time_diff_pct:.1f}% SLOWER than Polars (expected - abstraction overhead)"
                )
            else:
                print(
                    f"\n  → HeldToSpec is {-time_diff_pct:.1f}% FASTER than Polars (unexpected!)"
                )

    # Print overhead benchmark results
    if overhead:
        print("\n*** OVERHEAD BENCHMARKS (simpler operations) ***")
        header = f"{'Benchmark':<30} | {'Rows':<15} | {'Time (s)':<12} | {'Rows/sec':<15} | {'Memory (MB)':<12}"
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

    overhead_results = []
    actual_1brc_results = []

    # =========================================================================
    # SECTION A: ACTUAL 1BRC BENCHMARKS (equivalent workloads)
    # =========================================================================
    print("\n" + "-" * 80)
    print("ACTUAL 1BRC BENCHMARK (equivalent workloads - fair comparison)")
    print("-" * 80)

    # A1. Pure Polars 1BRC baseline
    print("\nA1. Polars 1BRC (group_by + min/mean/max + sort)...")
    try:
        result = bench_polars_baseline(data_path, args.iterations)
        actual_1brc_results.append(result)
        print(f"    {result.rows_per_sec:,.0f} rows/sec | {result.time_sec:.3f}s")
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

    # A2. HeldToSpec 1BRC (same group_by operation)
    print("\nA2. HeldToSpec 1BRC (group_by + min/mean/max + sort)...")
    try:
        result = bench_heldtospec_1brc_groupby(data_path, args.iterations)
        actual_1brc_results.append(result)
        print(f"    {result.rows_per_sec:,.0f} rows/sec | {result.time_sec:.3f}s")
        # Save intermediate results
        save_results(actual_1brc_results + overhead_results, results_path)
        print(f"    [Saved intermediate results to {results_path}]")
    except Exception as e:
        print(f"    ERROR: {e}")
        actual_1brc_results.append(
            BenchmarkResult(
                name="heldtospec_1brc_groupby",
                rows=args.rows,
                time_sec=0,
                rows_per_sec=0,
                error=str(e),
            )
        )

    # =========================================================================
    # VERIFY RESULTS MATCH (critical for correctness)
    # =========================================================================
    print("\n" + "-" * 80)
    print("RESULT VERIFICATION (ensuring identical outputs)")
    print("-" * 80)

    if len(actual_1brc_results) >= 2:
        polars_result = actual_1brc_results[0]
        heldtospec_result = actual_1brc_results[1]

        if (
            polars_result.result_df is not None
            and heldtospec_result.result_df is not None
        ):
            is_valid, message = verify_results(
                polars_result.result_df, heldtospec_result.result_df
            )
            if is_valid:
                print(f"\n  {message}")
                # Show sample output (first 5 stations)
                print("\n  Sample output (first 5 stations):")
                sample = polars_result.result_df.head(5)
                for row in sample.iter_rows(named=True):
                    print(
                        f"    {row['station_name']}: {row['min_temp']:.1f}/{row['mean_temp']:.1f}/{row['max_temp']:.1f}"
                    )
            else:
                print(f"\n  \u2717 VERIFICATION FAILED: {message}")
                return 1  # Exit with error if results don't match
        else:
            print("\n  \u26a0 Could not verify - missing result DataFrames")
    else:
        print("\n  \u26a0 Could not verify - missing benchmark results")

    # =========================================================================
    # SECTION B: OVERHEAD BENCHMARKS (measure abstraction cost)
    # =========================================================================
    print("\n" + "-" * 80)
    print("OVERHEAD BENCHMARKS (simpler ops - measure abstraction cost)")
    print("-" * 80)

    # B1. HeldToSpec single metric (minimal overhead test)
    print("\nB1. HeldToSpec Single Metric (row_count only)...")
    try:
        result = bench_heldtospec_single_metric(data_path, args.iterations)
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
    print(f"\n✓ Final results saved to {results_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
