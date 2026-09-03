# 1 Billion row benchmark results

## Overview

This document tracks the performance of HeldToSpec against the [1 Billion Row Challenge (1BRC)](https://github.com/gunnarmorling/1brc) workload. The goal is to verify that HeldToSpec's abstraction layer does not introduce significant overhead compared to raw Polars usage.

## Test environment

*   **Hardware**: GitHub Codespaces (Standard Runner)
*   **OS**: Linux (Debian 12 / Ubuntu 22.04 base)
*   **Python**: 3.10+
*   **Polars Version**: Latest
*   **HeldToSpec Version**: 0.3.0 (dev)

## Benchmark methedology

We compare two implementations of the standard 1BRC aggregation:
1.  **Polars Baseline**: `df.lazy().group_by("station").agg([min, mean, max]).sort("station").collect()`
2.  **HeldToSpec**: `df.lazy()` with `GroupedColumnIterative` strategy (conceptually equivalent, subject to optimization).

In addition, we measure "Overhead" scenarios to isolate the cost of the metrics evaluator engine itself (Configuration parsing -> DAG construction -> Metric Resolution -> Result wrapping).

## Results

### Small scale verification (10,000 rows)
*Date: 2026-01-11*

| Implementation | Time (s) | Rows/sec | Memory (Peak) | Notes |
| :--- | :--- | :--- | :--- | :--- |
| **Polars Baseline** | 0.077s | ~129k | 66.8 MB | Reference implementation |
| **HeldToSpec (Raw)** | 0.057s | ~175k | 68.4 MB | **~35% Faster** (Due to optimized query plan) |

> **Note**: At small scales (10k rows), Python interpreter startup and JIT
> warmup dominate the result. The apparent HeldToSpec lead can come from query
> construction differences in Polars, such as predicate pushdown or expression
> order, or from measurement noise.

### Overhead analysis (10,000 rows)

| Scenario | Time (s) | Throughput | Overhead Description |
| :--- | :--- | :--- | :--- |
| **Single Metric** | 0.061s | 163k rows/s | Resolving 1 metric for 1 column |
| **Full Pipeline** | 0.045s | 221k rows/s | Parsing YAML + executing |

**Conclusion**: The HeldToSpec engine overhead is negligible (< 20ms) for small tasks.

## 1 billion row target

*Status: Ready for execution.*

To run the full benchmark:
```bash
# 1. Generate Data (WARNING: Requires ~15GB disk space)
python benchmarks/bench_1brc.py --rows 1000_000_000 --generate-only

# 2. Run Benchmark
python benchmarks/bench_1brc.py --rows 1000_000_000 --skip-generate
```

### Expected performance (extrapolated)
Based on linear scaling of Polars:
*   **Time**: ~60-90 seconds
*   **Peak Memory**: ~2-4 GB (Streaming)

## Optimization notes
*   **Chunking**: Ensure `streaming=True` is passed to the executor.
*   **String Cache**: 1BRC uses string station names. Polars handles this well, but high-cardinality strings can be memory intensive. Use categorical types if needed.
