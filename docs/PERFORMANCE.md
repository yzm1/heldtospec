# Performance Guide

Quivra builds data sources as Polars `LazyFrame` objects where the source
format permits it. Performance depends on the input format, analysis scopes,
metrics, and storage system, so measure changes with representative data.

## Keep Work Lazy

Build transformations with Polars expressions and avoid collecting a frame
only to inspect its schema:

```python
columns = lazy_frame.collect_schema().names()
```

Each `collect()` executes a query. Repeated collection inside a per-column or
per-group loop can therefore scan the same source many times. When writing a
custom metric, use native Polars expressions where possible and materialize
data only when the calculation requires Python values.

## Select and Filter at the Source

Use `cols` and `row_filter` on a source file to limit data before analysis:

```yaml
sources:
  - name: transactions
    files:
      - alias: current
        path: data/transactions.parquet
        cols: [id, amount, status]
        row_filter: "status = 'active' AND amount > 0"
```

`row_filter` is parsed as a Polars SQL expression for file sources. Lazy scan
formats such as Parquet, CSV, JSONL, Arrow IPC, and TSV can benefit from
Polars predicate and projection pushdown. Standard JSON and XML are read
eagerly before the common selection and filtering steps are applied.

Database sources apply `cols` and `row_filter` by wrapping the configured SQL
query with a projection and `WHERE` clause. Treat both the query and filter as
trusted configuration. XML sources can also use `xpath` to choose records
during parsing.

## Metric Batching

Compatible registered metrics are batched into a single Polars `select`,
reducing repeated scans of the same data slice. Batching is enabled by
default. Disable it when diagnosing a custom metric:

```bash
quivra -c config.yaml --no-batch-metrics
```

Use the repository benchmark to compare batched and sequential execution on
the current environment:

```bash
python benchmarks/bench_batching.py
```

## Streaming Execution

Request the Polars streaming engine with:

```bash
quivra -c config.yaml --streaming
```

At the lower-level Python API, pass `streaming=True` to `PipelineExecutor`.
Quivra scopes Polars' engine affinity to the pipeline run. Polars can fall
back to in-memory execution for operations that the streaming engine cannot
run, so this flag does not guarantee that every workload fits in memory.
Measure both modes for the target pipeline; streaming can add overhead to
small workloads.

**Streaming can change a result in its last bits.** It aggregates in chunks, so
the summation order differs from in-memory execution. On a column of
`[1, 1, 1, 2, 2]`, `column_stddev` answers `0.5477225575051662` streaming and
`0.5477225575051661` not; where squared deviations overflow float64, one mode
may report `inf` and the other an undefined result. Each mode is deterministic
with itself — the same input gives the same answer every run — but the two are
not bit-identical.

The difference is at the scale of floating-point rounding — roughly `1e-16`
relative, the last bit of a float64 — so it does not reach any ordinary
threshold, z-score or anomaly tolerance. It matters only where values are
compared at that precision: hold the flag constant when recording and checking
an anomaly baseline, and when using `cross_run_output_stability` with a drift
threshold near zero. A threshold pinned to the last digit of a float is
mode-dependent, which is a reason not to pin one.

Batching (`--no-batch-metrics` disables it) carries no such caveat: it is
required to be answer-preserving and is tested as such.

## Sampling

Use CLI sampling for faster development runs:

```bash
# First 1,000 rows
quivra -c config.yaml --sample

# A reproducible random sample
quivra -c config.yaml --sample --sample-strategy random \
  --sample-size 5000 --sample-seed 42
```

Per-file sampling is configured inside the file entry:

```yaml
sources:
  - name: transactions
    files:
      - alias: current
        path: data/transactions.parquet
        sampling:
          strategy: stratified
          size: 1000
          seed: 42
          stratify_col: region
```

The strategies have different execution costs:

- `head` and `tail` remain lazy.
- Lazy `random` sampling counts the input and performs a deterministic
  hash-based ordering before taking the requested number of rows. It still
  scans the source.
- `stratified` materializes a lazy input to calculate exact proportional
  allocations.
- `auto` selects exact proportional `stratified` sampling when
  `stratify_col` is configured; otherwise it selects exact `random` sampling.

Source-level sampling overrides a sampling configuration supplied by the CLI
or Python caller.

## Parallel Tasks

Parallel execution uses a `ProcessPoolExecutor` for independent analysis
work:

```bash
# Use the detected CPU count
quivra -c config.yaml --parallel

# Use exactly four workers; this also enables parallel mode
quivra -c config.yaml --workers 4
```

When several workers are used and `--polars-threads` is not set, Quivra
divides the detected CPU count across workers and sets
`POLARS_MAX_THREADS` for each process. Set an explicit value when the default
would oversubscribe a shared or memory-constrained machine:

```bash
quivra -c config.yaml --workers 4 --polars-threads 2
```

Parallel execution is most useful when a pipeline has multiple independent
tasks. Polars operations already use multiple threads, so extra worker
processes are not automatically faster.

## JSON Streaming

Install the optional streaming dependency from a source checkout:

```bash
pip install -e ".[streaming]"
```

Set `json_prefix` to parse items incrementally with `ijson`:

```yaml
sources:
  - name: events
    files:
      - alias: current
        path: data/events.json
        json_prefix: data.events.item
```

For local JSON files at or above 100 MiB, Quivra also attempts to infer a
prefix and use streaming when `ijson` is installed. The defaults can be
changed before the process starts:

- `QUIVRA_JSON_STREAMING_THRESHOLD`: threshold in bytes (default
  `104857600`).
- `QUIVRA_JSON_STREAMING_BATCH_SIZE`: items per parser batch (default
  `10000`).

The parser returns a `LazyFrame`, but it first accumulates the parsed batches
into a Polars frame; JSON streaming reduces parser overhead and enables
incremental parsing, not a fully lazy end-to-end scan.

## Inspect Execution

Print query plans with the appropriate flag:

```bash
# Unoptimized logical plan
quivra -c config.yaml --explain

# Optimized plan, including pushdown decisions
quivra -c config.yaml --explain-optimized
```

Print source setup duration plus per-task duration and resident-memory delta:

```bash
quivra -c config.yaml --profile-timing
```

For Python-level profiling, use `--profile-execution`.

## Loader Caches

File loaders cache scan plans or eagerly parsed frames, depending on the
format, and CSV/JSONL schema inference is cached separately. The default LRU
size is controlled by `QUIVRA_FILE_CACHE_SIZE` at process startup; CSV/JSONL
schema inference length uses `QUIVRA_INFER_SCHEMA_LENGTH`.

Use `--no-cache` when the source may change during the same process or when
diagnosing stale data:

```bash
quivra -c config.yaml --no-cache
```

## See Also

- [Configuration reference](CONFIG_REFERENCE.md)
- [Profiling](PROFILING.md)
- [Debugging](DEBUGGING.md)
