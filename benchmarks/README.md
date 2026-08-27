# Benchmarks

These scripts measure Quivra ingestion, metric execution, batching, sampling,
streaming, and file-format behavior. They are executable workloads rather than
pytest tests; run them from the repository root in a development environment.

Performance results are machine- and dependency-specific. The checked-in
`RESULTS_*.md` files are dated snapshots, not guarantees for another host.

## Reproducible CI workload

The short, deterministic workload used for regression data is:

```bash
python benchmarks/ci_runner.py
```

It generates 10,000- and 100,000-row CSV and Parquet inputs under
`benchmarks/data/`, prints timing and peak-memory measurements, and writes
`benchmark_results.json` at the repository root. The reviewed baseline lives
beside the benchmark implementation at `benchmarks/benchmark_baseline.json`.

Compare that output with the committed baseline:

```bash
python benchmarks/check_regression.py
```

The check fails if the current or baseline file is missing, a baseline metric
is absent from the current run, or a lower-is-better measurement regresses by
more than the configured tolerance. See each JSON record for its unit and
direction.

## Focused workloads

| Script | Workload |
|---|---|
| `bench_ingest.py` | CSV and Parquet ingestion at standard sizes |
| `bench_metrics.py` | Representative metric execution and memory |
| `bench_batching.py` | Sequential versus batched metric evaluation |
| `bench_sampling.py` | Full-data versus sampled pipeline execution |
| `bench_streaming.py` | Eager versus streaming execution |
| `bench_all_formats.py` | Supported fast, medium, and slow file formats |
| `bench_glob.py` | Native glob scan versus sequential files |
| `bench_column_pruning.py` | Projection pushdown in Polars and Quivra |
| `bench_sink_vs_write.py` | Lazy sinks versus eager writers |
| `bench_1brc.py` | Quivra overhead and equivalent 1BRC-style aggregation |

Most focused scripts have intentionally fixed workloads so results remain
comparable. The scripts that expose options document them through `--help`:

```bash
python benchmarks/bench_1brc.py --help
python benchmarks/bench_1brc.py --rows 100_000 --iterations 3 --skip-full-pipeline
python benchmarks/bench_streaming.py --rows 1_000_000 --iter 3
python benchmarks/bench_sink_vs_write.py --rows 1_000_000
```

`bench_all_formats.py` exercises optional formats and therefore requires the
matching extras from `.[dev]`.

## Test-data generators

Generate the small deterministic ingestion fixtures:

```bash
python benchmarks/generate_test_data.py \
  --sizes 1000,10000,100000 \
  --format parquet \
  --out-dir benchmarks/data
```

Generate 1BRC-style data independently of the benchmark:

```bash
python benchmarks/generate_1b_data.py \
  --rows 1_000_000 \
  --output benchmarks/data/1M.csv

python benchmarks/generate_1b_data.py \
  --rows 10_000_000 \
  --output benchmarks/data/10M.parquet \
  --format parquet
```

Use `--all --output-dir benchmarks/data` to generate the standard 1K through
100M sizes. A billion-row CSV needs substantial disk, memory headroom, and
time; use `--chunk-size` to bound generation memory.

## Measurement protocol

For results intended to update a baseline:

1. Record the commit, Python and Polars versions, CPU, memory, operating
   system, and storage type.
2. Use an otherwise idle host with fixed power/performance settings.
3. Keep input generation outside the timed region.
4. Warm up the workload, run repeated samples, and compare the median rather
   than a single observation.
5. Compare equivalent outputs and assert correctness before reporting speed.
6. Treat timing and peak memory as lower-is-better measurements; explicitly
   mark any throughput measurement as higher-is-better.

Do not copy a result between unlike runners. Establish or refresh a baseline
on the same runner class used for the blocking regression job.
