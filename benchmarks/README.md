# Benchmarks

This directory contains performance benchmarking scripts and datasets for measuring Quivra's execution speed, memory usage, and scalability.

## Purpose

Benchmarks help:
- Track performance regressions across code changes
- Identify optimization opportunities
- Establish baseline performance metrics
- Validate scalability claims (e.g., "handles millions of rows")
- Compare different implementation approaches

## Structure

```
benchmarks/
├── README.md                # This file
├── benchmark_ingest.py      # Data loading performance
├── benchmark_metrics.py     # Metric computation speed
├── benchmark_dag.py         # DAG construction/execution
├── benchmark_memory.py      # Memory usage profiling
├── benchmark_e2e.py         # Full pipeline throughput
├── data/                    # Large test datasets
│   ├── 1k_rows.csv
│   ├── 10k_rows.csv
│   ├── 100k_rows.csv
│   ├── 1m_rows.csv
│   └── generate_data.py     # Script to create synthetic datasets
└── results/                 # Benchmark output logs
    ├── baseline_v0.1.0.json
    └── ...
```

## Running Benchmarks

```bash
# Run all benchmarks
python -m pytest benchmarks/ --benchmark-only

# Run specific benchmark
python benchmarks/bench_ingest.py

# With memory profiling
python -m memory_profiler benchmarks/benchmark_memory.py

# Generate comparison report
python benchmarks/compare_results.py results/baseline_v0.1.0.json results/current.json
```

## 1BRC Benchmark (bench_1brc.py)

The `bench_1brc.py` script implements the One Billion Row Challenge benchmark comparing:
1. Pure Polars baseline (best-known Python implementation)
2. Quivra single metric (row_count)
3. Quivra multiple metrics (min, mean, max, row_count)

### Quick Start

```bash
# Quick test (100K rows)
python benchmarks/bench_1brc.py --rows 100_000

# Standard benchmark (10M rows)
python benchmarks/bench_1brc.py --rows 10_000_000

# Full 1BRC (1B rows) - requires 15GB+ RAM
python benchmarks/bench_1brc.py --rows 1_000_000_000

# Generate data only
python benchmarks/bench_1brc.py --rows 100_000_000 --generate-only

# Skip regeneration, use existing data
python benchmarks/bench_1brc.py --rows 10_000_000 --skip-generate
```

### Benchmark Results (January 2026)

| Scale | Polars Baseline | Quivra Single | Quivra Multiple |
|-------|-----------------|---------------|-----------------|
| 100K rows | 2.2M rows/s | 2.6M rows/s | 0.9M rows/s |
| 1M rows | 5.8M rows/s | 7.4M rows/s | 2.0M rows/s |
| 10M rows | 5.3M rows/s | **7.4M rows/s** | 5.8M rows/s |

### Key Findings
- Quivra matches or exceeds Polars baseline for simple metrics
- Best performance at 10M row scale
- Memory efficient: 1.1GB for 10M rows

## Tools and Libraries

Recommended tools for benchmarking:
- **pytest-benchmark**: Automated timing with statistical analysis
- **memory_profiler**: Line-by-line memory usage
- **cProfile/snakeviz**: Detailed CPU profiling
- **time**: Simple Unix timing for E2E benchmarks
- **psutil**: System resource monitoring

## 1BRC Data Generator

The `generate_1b_data.py` script generates 1BRC-style (One Billion Row Challenge) weather station data for benchmarking:

### Quick Start

```bash
# Generate 1 million rows (default comma-separated)
python generate_1b_data.py --rows 1_000_000 --output data/1M.csv

# Generate 10 million rows in Parquet format
python generate_1b_data.py --rows 10_000_000 --output data/10M.parquet --format parquet

# Generate all standard sizes (1K, 10K, 100K, 1M, 10M, 100M)
python generate_1b_data.py --all --output-dir data/

# Generate 1 billion rows (warning: ~12GB)
python generate_1b_data.py --rows 1_000_000_000 --output data/1B.csv
```

### Data Format

The generated data follows the 1BRC format:

```csv
station_name,temperature
Hamburg,12.0
Bulawayo,8.9
Palembang,38.8
```

- **station_name**: String, one of 413 unique weather station names
- **temperature**: Float, range -99.9 to 99.9 with one decimal place

### Estimated File Sizes

| Rows | CSV Size | Parquet Size |
|------|----------|--------------|
| 1K | ~14 KB | ~5 KB |
| 10K | ~140 KB | ~30 KB |
| 100K | ~1.4 MB | ~150 KB |
| 1M | ~13.6 MB | ~3.3 MB |
| 10M | ~136 MB | ~33 MB |
| 100M | ~1.4 GB | ~330 MB |
| 1B | ~13.6 GB | ~3.3 GB |

See `RESEARCH_1BRC.md` for detailed research on the 1BRC challenge.

## Benchmark Guidelines

1. **Isolation**: Run on idle system, close other applications
2. **Repetition**: Run multiple iterations to account for variance
3. **Realistic Data**: Use data sizes that match production scenarios
4. **Version Control**: Commit baseline results for comparison
5. **Reproducibility**: Document system specs (CPU, RAM, Python version)

## Example Benchmark Script

```python
import pytest
import pandas as pd
from quivra.ingest import load_dataframe

@pytest.mark.benchmark
def test_load_csv_10k(benchmark):
    result = benchmark(load_dataframe, "benchmarks/data/10k_rows.csv")
    assert len(result) == 10000

if __name__ == "__main__":
    # Direct execution for profiling
    df = load_dataframe("benchmarks/data/10k_rows.csv")
    print(f"Loaded {len(df)} rows")
```

## Performance Targets

Current targets (subject to change):
- **CSV ingestion**: >100k rows/second
- **Metric computation**: <10ms per metric for 10k rows
- **DAG construction**: <100ms for 50-node graph
- **Memory usage**: <500MB for 1M rows
- **E2E pipeline**: <5s for 100k rows with 10 metrics

## Continuous Performance Testing

Benchmarks should be run:
- Before major releases
- When optimizing performance-critical code
- After implementing caching or other perf improvements
- When adding metrics that process large datasets

Track results over time to catch regressions early.
