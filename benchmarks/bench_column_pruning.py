"""
Benchmark column pruning impact on scan performance.

This benchmark verifies that Polars (and Quivra) can efficiently scan
only required columns from a wide table, rather than reading all columns.
"""
import polars as pl
import time
import subprocess
from pathlib import Path

# Parameters
ROWS = 1_000_000  # 1M rows for quick feedback in dev container
COLS = 50         # Wide table with 50 columns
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
    result_all = lf.select(exprs).collect()
    dur_all = time.time() - start
    print(f"All Columns Time: {dur_all:.4f}s")
    
    # Scenario 2: Scan ONE column and sum it
    print("Scenario 2: Scan 1 column (Sum 1)")
    start = time.time()
    lf = pl.scan_parquet(FILE_PATH)
    result_one = lf.select(pl.col("col_0").sum()).collect()
    dur_one = time.time() - start
    print(f"Single Column Time: {dur_one:.4f}s")
    
    if dur_one < dur_all:
        speedup = dur_all / dur_one
        print(f"\n✓ SUCCESS: Pruning observed. Speedup: {speedup:.2f}x")
    else:
        print("\n✗ WARNING: No speedup observed (maybe cached).")


def benchmark_quivra_e2e():
    """
    Benchmark Quivra end-to-end with column pruning.
    
    We test:
    - Config A: Check ALL columns (each_column scope)
    - Config B: Check ONE column
    
    Expected: Config B should be faster if pruning is effective.
    """
    print("-" * 50)
    print("Benchmarking Quivra E2E Column Pruning")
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
    
    # Write configs to temp files
    cfg_all_path = "benchmarks/config_pruning_all.yaml"
    cfg_one_path = "benchmarks/config_pruning_one.yaml"
    
    with open(cfg_all_path, "w") as f:
        f.write(config_all)
        
    with open(cfg_one_path, "w") as f:
        f.write(config_one)
        
    def run_quivra(cfg_path):
        """Run quivra with given config and measure execution time."""
        start = time.time()
        ret = subprocess.run(
            ["quivra", "-c", cfg_path, "--quiet"],
            capture_output=True
        )
        dur = time.time() - start
        
        if ret.returncode != 0:
            print(f"Error running {cfg_path}:")
            print(ret.stderr.decode())
            print(ret.stdout.decode())
            
        return dur

    print("Running Quivra (All Cols)...")
    dur_all = run_quivra(cfg_all_path)
    print(f"Time: {dur_all:.4f}s")
    
    print("Running Quivra (One Col)...")
    dur_one = run_quivra(cfg_one_path)
    print(f"Time: {dur_one:.4f}s")
    
    # Note: E2E includes overhead (startup, config parsing, etc.)
    # So speedup will be less dramatic than Polars-only.
    if dur_one < dur_all:
        speedup = dur_all / dur_one
        print(f"\n✓ SUCCESS: Quivra Pruning observed. Speedup: {speedup:.2f}x")
    else:
        print("\n✗ WARNING: No speedup observed in Quivra E2E.")


if __name__ == "__main__":
    generate_data()
    benchmark_polars_pruning()
    benchmark_quivra_e2e()
    
    print("\n" + "=" * 50)
    print("Benchmark complete.")
    print("Expected: Column pruning shows 2x+ speedup in Polars direct,")
    print("and smaller but measurable speedup in Quivra E2E.")
    print("=" * 50)
