"""
Benchmark column pruning impact on scan performance.

This benchmark times summing one column versus all columns of a wide table,
directly in Polars and end to end through the HeldToSpec CLI.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import polars as pl

COLS = 50  # Wide table with 50 columns
FILE_PATH = Path("benchmarks/data/wide_table.parquet")


def generate_data(rows: int) -> None:
    """Generate a wide Parquet table if it doesn't exist."""
    if FILE_PATH.exists() and pl.scan_parquet(FILE_PATH).collect_schema().len() == COLS:
        existing = pl.scan_parquet(FILE_PATH).select(pl.len()).collect().item()
        if existing == rows:
            print(f"Using existing file: {FILE_PATH}")
            return

    print(f"Generating {rows:,} rows x {COLS} cols...")
    FILE_PATH.parent.mkdir(parents=True, exist_ok=True)

    # Generate data: each column is just the column index repeated
    data = {f"col_{i}": [i] * rows for i in range(COLS)}
    df = pl.DataFrame(data)

    print("Writing parquet...")
    df.write_parquet(FILE_PATH)
    print("Done generating.")


def _report_ratio(label: str, dur_all: float, dur_one: float) -> None:
    """Report the measured ratio without claiming more than one run shows."""
    print(
        f"\n{label}: one column took {dur_one:.4f}s versus {dur_all:.4f}s for all "
        f"columns ({dur_all / dur_one:.2f}x, single run each)."
    )


def benchmark_polars_pruning() -> None:
    """
    Benchmark Polars scan with ALL columns vs ONE column.
    This verifies that Polars column pruning works at the scan level.
    """
    print("-" * 50)
    print("Benchmarking Polars Direct Column Pruning")
    print("-" * 50)

    # Scenario 1: Scan ALL columns and sum them
    print("Scenario 1: Scan ALL columns (Sum all)")
    start = time.time()
    lf = pl.scan_parquet(FILE_PATH)
    exprs = [pl.col(c).sum() for c in lf.collect_schema().names()]
    lf.select(exprs).collect()
    dur_all = time.time() - start
    print(f"All Columns Time: {dur_all:.4f}s")

    # Scenario 2: Scan ONE column and sum it
    print("Scenario 2: Scan 1 column (Sum 1)")
    start = time.time()
    lf = pl.scan_parquet(FILE_PATH)
    lf.select(pl.col("col_0").sum()).collect()
    dur_one = time.time() - start
    print(f"Single Column Time: {dur_one:.4f}s")

    _report_ratio("Polars", dur_all, dur_one)


def benchmark_heldtospec_e2e() -> None:
    """
    Benchmark HeldToSpec end-to-end with column pruning.

    We test:
    - Config A: Check ALL columns (each_column scope)
    - Config B: Check ONE column

    Expected: Config B should be faster if pruning is effective.
    """
    print("-" * 50)
    print("Benchmarking HeldToSpec E2E Column Pruning")
    print("-" * 50)

    # Config A: Check ALL Columns using each_column scope
    config_all = f"""
sources:
  - name: wide_table
    files:
      - alias: main
        path: {FILE_PATH.absolute()}

validate:
  - name: check_all
    dataset: wide_table
    scope: each_column
    checks:
      - column_sum
"""

    # Config B: Check ONE Column
    config_one = f"""
sources:
  - name: wide_table
    files:
      - alias: main
        path: {FILE_PATH.absolute()}

validate:
  - name: check_one
    dataset: wide_table
    scope: each_column
    column_metrics:
      - cols: [col_0]
        metrics: [column_sum]
"""

    # Written to a temporary directory, which is what the line above always
    # said they were. Writing them into `benchmarks/` put two generated files
    # under version control whose `path:` is `FILE_PATH.absolute()` -- so each
    # committed copy recorded whatever machine last ran this, and the project
    # rename rewrote one of those absolute paths to a directory that does not
    # exist. Running the benchmark then dirtied the working tree and tripped
    # the rename guard, which is how it was found.
    scratch = Path(tempfile.mkdtemp(prefix="heldtospec-pruning-"))
    try:
        cfg_all_path = scratch / "config_pruning_all.yaml"
        cfg_one_path = scratch / "config_pruning_one.yaml"
        cfg_all_path.write_text(config_all, encoding="utf-8")
        cfg_one_path.write_text(config_one, encoding="utf-8")

        print("Running HeldToSpec (All Cols)...")
        dur_all = _run_heldtospec(cfg_all_path)
        print(f"Time: {dur_all:.4f}s")

        print("Running HeldToSpec (One Col)...")
        dur_one = _run_heldtospec(cfg_one_path)
        print(f"Time: {dur_one:.4f}s")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    # Each time is a whole CLI process, so interpreter start-up, imports, and
    # config parsing are included and dilute the difference.
    _report_ratio("HeldToSpec CLI (end to end)", dur_all, dur_one)


def _run_heldtospec(cfg_path: Path) -> float:
    """Run the CLI from this interpreter and return its wall time."""
    start = time.time()
    ret = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(cfg_path), "--quiet"],
        capture_output=True,
    )
    dur = time.time() - start
    if ret.returncode != 0:
        raise RuntimeError(
            f"heldtospec failed on {cfg_path.name} with exit {ret.returncode}:\n"
            f"{ret.stderr.decode()}{ret.stdout.decode()}"
        )
    return dur


def main() -> int:
    global FILE_PATH
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows",
        type=int,
        default=1_000_000,
        help="Rows in the generated 50-column table (default: 1000000)",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=FILE_PATH.parent,
        help="Directory for the generated table (default: benchmarks/data)",
    )
    args = parser.parse_args()
    FILE_PATH = args.data_dir / "wide_table.parquet"

    generate_data(args.rows)
    benchmark_polars_pruning()
    benchmark_heldtospec_e2e()
    print("\nBenchmark complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
