# Benchmarks

These scripts measure HeldToSpec ingestion, metric execution, batching, sampling,
streaming, and file-format behavior. They are executable workloads rather than
pytest tests; run them from the repository root in a development environment.

Performance results are machine- and dependency-specific.

## Automated profiles

The deterministic PR workload used for blocking regression data is:

```bash
python benchmarks/ci_runner.py --profile pr
```

It covers CSV and Parquet ingestion, a representative metric bundle, sequential
and batched pipelines, full/head/random sampling, joins, glob ingestion,
projection pushdown, config loading, metric-plugin discovery, warmed steady
state, configured outputs/history/hooks/thresholds, cancellation, timeout, and
memory-preflight overhead. Every case runs in an isolated process, checks its
semantic output, and reports median time and median peak RSS. Inputs are
generated outside the timed region. The warmed `steady_*` workloads and the
other workloads defined in `extended_workloads.py` report an internal timer.
The remaining cases time the whole child process. Their times therefore include
interpreter start-up and imports, which dominate at these input sizes.

The scheduled profile covers slower or optional families:

```bash
python benchmarks/ci_runner.py --profile nightly
```

That profile exercises Arrow, JSONL, TSV, Avro, Excel, XML, and TOML ingestion;
eager and lazy CSV/Parquet writes; 1BRC-style grouped aggregation; row-count
scale curves through ten million rows; high-cardinality and skewed groups;
one-to-one, many-to-one, many-to-many, outer, skewed, and multi-hop joins; wide
schemas; small-file counts; concurrent pipelines; and difficult null, Unicode,
long-string, categorical, and nested-JSON inputs. `check_scaling.py` fits
log-log complexity exponents and fails the scheduled run if a configured curve
becomes superlinear beyond its reviewed allowance.

Local connectors have their own scheduled profile:

```bash
python benchmarks/ci_runner.py --profile connectors
```

It covers SQLite, DuckDB, and streaming JSON. The manual **External connector
benchmarks** workflow covers PostgreSQL and S3-compatible storage using
repository secrets and variables; see "External connector setup" below. The
separate `bench_streaming.py` nightly gate checks scaled memory growth at one
million versus eight million rows. Together, the profiles account for every
focused and extended workload in `benchmark_manifest.json`; a unit test rejects
an unassigned new script or unknown workload.

The profiles generate inputs under `benchmarks/data/`, print timing and
peak-memory measurements, and write a versioned JSON report. CI runs the PR
profile once against the pull request's base commit and once against the
proposed commit on the same runner, with the same dependency environment and
generated inputs. This paired comparison avoids treating differences between a
developer machine and a GitHub-hosted runner as code regressions. On a push to
`main`, the comparison commit is the prior revision. Scheduled profiles compare
against the newest recorded run that passed its own gate, with a 25%
tolerance. A run that regresses is kept in the history as evidence but never
becomes the comparison point.

The committed `benchmark_baseline.json` remains a complete local reference and
guards the metric contract, but it is not CI's performance comparator. A local
comparison is useful only when the current run and snapshot came from a
meaningfully equivalent environment:

```bash
python benchmarks/check_regression.py
```

The check fails if the current or baseline file is missing, a baseline metric
is absent from the current run, or a lower-is-better measurement regresses by
more than the configured tolerance. See each JSON record for its unit and
direction.

Select one workload when investigating a connector or stress case:

```bash
python benchmarks/ci_runner.py \
  --profile nightly \
  --workload join_stress_many_to_many_50000
```

## History, comparison, and notifications

`benchmark_history.py` appends a report to a bounded, versioned history and
writes a Markdown comparison suitable for a GitHub Actions job summary:

```bash
python benchmarks/benchmark_history.py \
  --current nightly_benchmark_results.json \
  --previous-history previous/nightly_benchmark_history.json \
  --history nightly_benchmark_history.json \
  --summary nightly_benchmark_summary.md
```

Nightly streaming, comprehensive, and connector jobs download the newest
unexpired history artifact of their own name, retain the newest 30 runs,
compare like-named metrics, append the Markdown table to the job summary, and
upload the raw report, history, and summary for 90 days. A first run or expired artifact starts
a new history explicitly. The weekly 15-minute soak uses the same mechanism and
also gates maximum RSS and file-descriptor growth.

GitHub marks a regression as a failed workflow, so normal Actions failure
notifications apply. Scheduled benchmark and soak workflows also open or
update a deduplicated GitHub issue with a run link, then comment and close it
after recovery. To receive alerts, enable repository Actions notifications and
subscribe to the generated `[benchmark]` issue; teams can route that issue or
workflow failure through their existing GitHub notification integration.

## External connector setup

Run `.github/workflows/benchmark-external.yml` manually after configuring:

| Connector | Repository secrets | Repository variables |
|---|---|---|
| PostgreSQL | `BENCHMARK_POSTGRES_URI` | `BENCHMARK_POSTGRES_ROWS`, optional `BENCHMARK_POSTGRES_QUERY` |
| S3-compatible | `BENCHMARK_S3_URI`, `BENCHMARK_AWS_ACCESS_KEY_ID`, `BENCHMARK_AWS_SECRET_ACCESS_KEY` | `BENCHMARK_S3_ROWS`, optional `BENCHMARK_AWS_ENDPOINT_URL`, `BENCHMARK_AWS_REGION` |

The row-count variables are correctness assertions, not estimates. Missing
configuration fails closed instead of silently skipping the connector.

## Long-duration soak

The scheduled command runs for at least 15 minutes and 100 iterations. Use a
short duration locally while changing the harness:

```bash
python benchmarks/soak_runner.py \
  --duration-seconds 10 \
  --min-iterations 10 \
  --output soak_results.json
```

## Focused workloads

| Script | Workload |
|---|---|
| `bench_ingest.py` | CSV and Parquet ingestion at standard sizes |
| `bench_metrics.py` | Representative metric execution and memory |
| `bench_batching.py` | Sequential versus batched metric evaluation |
| `bench_sampling.py` | Full-data versus sampled pipeline execution |
| `bench_streaming.py` | Peak-memory growth of streaming execution between two input sizes (the nightly gate) |
| `bench_all_formats.py` | Supported fast, medium, and slow file formats |
| `bench_glob.py` | Native glob scan versus sequential files |
| `bench_column_pruning.py` | Projection pushdown in Polars and HeldToSpec |
| `bench_sink_vs_write.py` | Lazy sinks versus eager writers |
| `bench_1brc.py` | HeldToSpec metric and pipeline timings on 1BRC-style data, beside a plain-Polars reference |

CI runs none of these scripts except `bench_streaming.py`; the automated
profiles above cover similar ground. The focused scripts remain useful for
local investigation and larger manual scales. Each documents its options
through `--help`:

```bash
python benchmarks/bench_1brc.py --help
python benchmarks/bench_1brc.py --rows 100_000 --iterations 3 --skip-full-pipeline
python benchmarks/bench_streaming.py --lower-rows 1000000 --upper-rows 2000000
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

Do not copy a result between unlike runners. For a durable local reference,
establish or refresh a baseline on the same runner class and dependency
environment. The blocking CI gate enforces this automatically with paired
base/current runs.
