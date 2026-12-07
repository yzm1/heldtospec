# Performance guide

HeldToSpec builds data sources as Polars `LazyFrame` objects where the source
format permits it. Performance depends on the input format, analysis scopes,
metrics, and storage system, so measure changes with representative data.

## Keep work lazy

Build transformations with Polars expressions and avoid collecting a frame
only to inspect its schema:

```python
columns = lazy_frame.collect_schema().names()
```

Each `collect()` executes a query. Repeated collection inside a per-column or
per-group loop can therefore scan the same source many times. When writing a
custom metric, use native Polars expressions where possible and materialize
data only when the calculation requires Python values.

## Select and filter at the source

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

## Metric batching

Compatible registered metrics are batched into a single Polars `select`,
reducing repeated scans of the same data slice. Batching is enabled by
default. Disable it when diagnosing a custom metric:

```bash
heldtospec -c config.yaml --no-batch-metrics
```

Use the repository benchmark to compare batched and sequential execution on
the current environment:

```bash
python benchmarks/bench_batching.py
```

## Streaming execution

Request the Polars streaming engine with:

```bash
heldtospec -c config.yaml --streaming
```

At the lower-level Python API, pass `streaming=True` to `PipelineExecutor`.
HeldToSpec scopes Polars' engine affinity to the pipeline run. Polars can fall
back to in-memory execution for operations that the streaming engine cannot
run, so this flag does not guarantee that every workload fits in memory.
Measure both modes for the target pipeline; streaming can add overhead to
small workloads.

**Streaming can change a result in its last bits.** It aggregates in chunks, so
the summation order differs from in-memory execution. On 500,000 rows of
300,000 ones and 200,000 twos, `column_stddev` answers `0.4898984384553191`
streaming and `0.48989843845531905` not; where squared deviations overflow
float64, one mode may report `inf` and the other an undefined result. Each mode
is deterministic with itself — the same input gives the same answer every run,
verified over repeated runs — but the two are not bit-identical.

The size matters and the digits do not. An earlier version of this note used a
five-row column, which reproduced when it was written and does not on Polars
1.43.2: a frame that small is no longer chunked, so both modes now agree on it
exactly. The exact digits above are similarly a property of the current Polars
and will move again. What holds is the shape — a difference at the last bit,
appearing once the data is large enough to be chunked — and that is what
`tests/integration/test_streaming_matches_in_memory.py` asserts, rather than
any particular decimal.

The difference is at the scale of floating-point rounding — roughly `1e-16`
relative, the last bit of a float64 — so it does not reach any ordinary
threshold, z-score or anomaly tolerance. It matters only where values are
compared at that precision: hold the flag constant when recording and checking
an anomaly baseline, and when using `cross_run_output_stability` with a drift
threshold near zero. A threshold pinned to the last digit of a float is
mode-dependent, which is a reason not to pin one.

Batching (`--no-batch-metrics` disables it) carries no such caveat: it is
required to be answer-preserving and is tested as such.

## Precision on large-magnitude columns

Spread metrics are defined on deviations from the mean, so adding a constant
to every value cannot change them. In float64 that holds exactly only while
the values stay well below the point where the offset crowds out the
differences being measured. Measured on a small column:

| Offset | `column_stddev` | `column_skewness` | `column_kurtosis` |
|---|---|---|---|
| up to `1e9` | exact | exact | exact |
| `1e12` | 2.3e-10 | 5.8e-05 | 3.8e-04 |
| `1e15` | 1.1e-04 | 3.9e-02 | **2.6e-01** |

The ordering is the mathematics rather than an implementation choice:
skewness and kurtosis are third and fourth standardised moments, so they
amplify the cancellation that standard deviation only begins to feel.

This is worth knowing before profiling a column of Unix nanosecond timestamps
(around `1.7e18`), large monetary amounts held in minor units, or anything
else whose magnitude dwarfs its spread. Kurtosis on such a column can be
wrong by a quarter of its own value. Subtracting a constant baseline — or
storing an offset column — restores full precision, because the metric only
ever needed the deviations.

`tests/property/test_a_constant_offset_does_not_move_a_spread_metric.py`
asserts the exact invariance below `1e9` and pins these figures as upper
bounds, so a change that makes precision worse fails rather than being found
by a user.

### Values near the float64 ceiling

A column holding values close to `1.8e308` can make a metric return infinity
from finite input. `column_median` on `[1e308, -1e308]` answers `inf`, where
the mathematically correct answer is `0.0` — Python's `statistics.median`
gives `0.0` for the same list. `column_stddev` on it answers `inf` too,
against a true value of about `1.41e308`, which float64 can represent.

Both come from Polars' aggregation overflowing, and HeldToSpec reports what
Polars computes. HeldToSpec deliberately does not guard against it: detection means proving
the input was finite before trusting the output, which is a full column scan
on every metric, for data that is already at the edge of the type.

An infinite result can look valid downstream. It satisfies every `min:`
threshold and fails every `max:` one,
so a gate keeps working and quietly means something else. If a column can
reach that magnitude, rescale it before profiling.

## Sampling

Use CLI sampling for faster development runs:

```bash
# First 1,000 rows
heldtospec -c config.yaml --sample

# A reproducible random sample
heldtospec -c config.yaml --sample --sample-strategy random \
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

## Parallel tasks

Parallel execution uses a `ProcessPoolExecutor` for independent analysis
work:

```bash
# Use the detected CPU count
heldtospec -c config.yaml --parallel

# Use exactly four workers; this also enables parallel mode
heldtospec -c config.yaml --workers 4
```

When you use several workers and omit `--polars-threads`, HeldToSpec
divides the detected CPU count across workers and sets
`POLARS_MAX_THREADS` for each process. If `POLARS_MAX_THREADS` is already set,
HeldToSpec leaves it alone, which keeps a container CPU limit in force. Set
an explicit value when the default would oversubscribe a shared or
memory-constrained machine:

```bash
heldtospec -c config.yaml --workers 4 --polars-threads 2
```

Parallel execution is most useful when a pipeline has multiple independent
tasks. Polars operations already use multiple threads, so extra worker
processes are not automatically faster.

## JSON streaming

Install the optional streaming dependency:

```bash
python -m pip install "heldtospec[streaming]"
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

For local JSON files at or above 100 MiB, HeldToSpec also attempts to infer a
prefix and use streaming when `ijson` is installed. The defaults can be
changed before the process starts:

- `HELDTOSPEC_JSON_STREAMING_THRESHOLD`: threshold in bytes (default
  `104857600`).
- `HELDTOSPEC_JSON_STREAMING_BATCH_SIZE`: items per parser batch (default
  `10000`).

The parser returns a `LazyFrame`, but it first accumulates the parsed batches
into a Polars frame; JSON streaming reduces parser overhead and enables
incremental parsing, not a fully lazy end-to-end scan.

## Inspect execution

Print query plans with the appropriate flag:

```bash
# Unoptimized logical plan
heldtospec -c config.yaml --explain

# Optimized plan, including pushdown decisions
heldtospec -c config.yaml --explain-optimized
```

Print source setup duration plus per-task duration and resident-memory delta:

```bash
heldtospec -c config.yaml --profile-timing
```

For Python-level profiling, use `--profile-execution`.

## Loader caches

File loaders cache scan plans or eagerly parsed frames, depending on the
format, and CSV/JSONL schema inference is cached separately. The default LRU
size is controlled by `HELDTOSPEC_FILE_CACHE_SIZE` at process startup; CSV/JSONL
schema inference length uses `HELDTOSPEC_INFER_SCHEMA_LENGTH`.

Use `--no-cache` when the source may change during the same process or when
diagnosing stale data:

```bash
heldtospec -c config.yaml --no-cache
```

## See also

- [Configuration reference](CONFIG_REFERENCE.md)
- [Profiling](PROFILING.md)
- [Debugging](DEBUGGING.md)
