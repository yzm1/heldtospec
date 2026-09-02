"""
Benchmark column pruning impact on scan performance.

This benchmark verifies that Polars (and HeldToSpec) can efficiently scan
only required columns from a wide table, rather than reading all columns.
"""

import subprocess
import tempfile
import time
from pathlib import Path

import polars as pl

# Parameters
ROWS = 1_000_000  # 1M rows for quick feedback in dev container
COLS = 50  # Wide table with 50 columns
DATA_DIR = Path("benchmarks/data")
FILE_PATH = DATA_DIR / "wide_table.parquet"


def generate_data():
    """Generate a wide Parquet table if it doesn't exist."""
    if FILE_PATH.exists():
        print(f"Using existing file: {FILE_PATH}")
        return

    print(f"Generating {ROWS:,} rows x {COLS} cols...")
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Generate data: each column is just the column index repeated
    data = {f"col_{i}": [i] * ROWS for i in range(COLS)}
    df = pl.DataFrame(data)

    print("Writing parquet...")
    df.write_parquet(FILE_PATH)
    print("Done generating.")


def benchmark_polars_pruning():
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

    if dur_one < dur_all:
        speedup = dur_all / dur_one
        print(f"\n✓ SUCCESS: Pruning observed. Speedup: {speedup:.2f}x")
    else:
        print("\n✗ WARNING: No speedup observed (maybe cached).")


def benchmark_heldtospec_e2e():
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
    scope:
      strategy: column
      columns: [col_0]
    checks:
      - column_sum
"""

    # Written to a temporary directory, which is what the line above always
    # said they were. Writing them into `benchmarks/` put two generated files
    # under version control whose `path:` is `FILE_PATH.absolute()` -- so each
    # committed copy recorded whatever machine last ran this, and the project
    # rename rewrote one of those absolute paths to a directory that does not
    # exist. Running the benchmark then dirtied the working tree and tripped
    # the rename guard, which is how it was found.
    scratch = tempfile.mkdtemp(prefix="heldtospec-pruning-")
    cfg_all_path = str(Path(scratch) / "config_pruning_all.yaml")
    cfg_one_path = str(Path(scratch) / "config_pruning_one.yaml")

    with open(cfg_all_path, "w") as f:
        f.write(config_all)

    with open(cfg_one_path, "w") as f:
        f.write(config_one)

    def run_heldtospec(cfg_path):
        """Run heldtospec with given config and measure execution time."""
        start = time.time()
        ret = subprocess.run(
            ["heldtospec", "-c", cfg_path, "--quiet"], capture_output=True
        )
        dur = time.time() - start

        if ret.returncode != 0:
            print(f"Error running {cfg_path}:")
            print(ret.stderr.decode())
            print(ret.stdout.decode())

        return dur

    print("Running HeldToSpec (All Cols)...")
    dur_all = run_heldtospec(cfg_all_path)
    print(f"Time: {dur_all:.4f}s")

    print("Running HeldToSpec (One Col)...")
    dur_one = run_heldtospec(cfg_one_path)
    print(f"Time: {dur_one:.4f}s")

    # Note: E2E includes overhead (startup, config parsing, etc.)
    # So speedup will be less dramatic than Polars-only.
    if dur_one < dur_all:
        speedup = dur_all / dur_one
        print(f"\n✓ SUCCESS: HeldToSpec Pruning observed. Speedup: {speedup:.2f}x")
    else:
        print("\n✗ WARNING: No speedup observed in HeldToSpec E2E.")


if __name__ == "__main__":
    generate_data()
    benchmark_polars_pruning()
    benchmark_heldtospec_e2e()

    print("\n" + "=" * 50)
    print("Benchmark complete.")
    print("Expected: Column pruning shows 2x+ speedup in Polars direct,")
    print("and smaller but measurable speedup in HeldToSpec E2E.")
    print("=" * 50)
