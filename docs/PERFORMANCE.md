# Performance Guide

This document summarizes practical performance guidance for Quivra, with a focus on Polars lazy evaluation.

## Key Principle: Stay Lazy

Quivra builds datasets as `polars.LazyFrame` and evaluates analysis tasks against lazy data sources.

Prefer:
- Build transformations as `LazyFrame` expressions
- Collect only at the boundaries (final output / reporting)

Avoid:
- Calling `.collect()` inside loops
- Repeatedly collecting to access schema/columns

## Common Pitfalls

### 1) Accidental early materialization

If you call `.collect()` too early, you lose query optimization and may scan the same source multiple times.

Bad:

```python
lf = pl.scan_csv(path)
df = lf.collect()  # too early
# more work...
```

Better:

```python
lf = pl.scan_csv(path)
lf = lf.with_columns(pl.col("value1").cast(pl.Float64))
# keep chaining; collect once at the end
```

### 2) Multiple scans due to repeated actions

Each `collect()` (or `fetch()`) triggers execution. If you need multiple derived results, try to compute them in one pass.

### 3) Using Python loops where expressions work

Prefer vectorized expressions:

```python
lf = lf.with_columns(
    (pl.col("value1") / pl.col("value2")).alias("ratio")
)
```

### 4) Repeated schema inspection that forces work

In Polars, collecting the full frame to "see columns" is expensive.

Prefer:

```python
cols = lf.collect_schema().names()
```

Avoid:

```python
cols = lf.collect().columns  # forces full execution
```

### 5) Collecting inside per-column / per-group evaluation

If you collect inside loops, runtime grows quickly with number of columns/groups.
This is especially easy to do accidentally in strategies that iterate (per-column metrics, grouped analysis).

Rule of thumb: keep the dataset lazy while generating slices; collect only once per final output or when a metric truly requires an eager frame.

## Practical Tips in Quivra

### Cache usage

Quivra includes optional file-load caching for repeated reads of the same file path.

- If you are running many analyses repeatedly in the same process, caching can reduce IO/parse overhead.
- If you need strict freshness or are memory-constrained, disable caching via CLI when available.

### Schema access

When you only need column names/types, prefer schema-level operations (e.g., `collect_schema()`) rather than materializing the full dataset.

### Column selection

Restrict columns as early as possible:
- Use `cols` in file sources
- Use `rename` to avoid downstream confusion
- Use `row_query` to filter early

### Joins

Joins can dominate runtime on large inputs.

Tips:
- Select only needed columns from each source before joining
- Prefer inner joins when possible (smaller result)
- Validate join keys early to fail fast

## Streaming Execution

Quivra leverages Polars' streaming engine to handle datasets larger than available RAM.

### How to Enable

Use the `--streaming` CLI flag:

```bash
quivra -c my_analysis.yaml --streaming
```

Or set the environment variable:
`QUIVRA_STREAMING=1`

### When to Use

- **Low Memory**: When working on machines with limited RAM (e.g., CI runners, laptops).
- **Huge Datasets**: When processing files significantly larger than memory (e.g., 50GB CSV on 16GB RAM).

### How It Works

When enabled, Quivra instructs Polars to use its streaming engine where possible:
- Metrics that perform aggregations will use `.collect(streaming=True)`.
- Data is processed in chunks, keeping memory usage low and stable.

### Limitations & Trade-offs

- **Compatibility**: Not all Polars operations support streaming (e.g., some complex joins, pivots, or custom Python UDFs). If an operation is not supported, Polars typically falls back to the default engine, but in some edge cases it might raise an error or warning.
- **Performance**: Streaming adds overhead for small datasets. It is generally slower than the default engine if data fits comfortably in RAM.
- **Support**: Custom metrics must explicitly opt-in to receive the `streaming=True` parameter. Built-in aggregation metrics (sum, count, mean, min, max) fully support it.

## Profiling & Observability

Quivra provides built-in tools to help you understand where time and resources are being spent during pipeline execution.

### `--profile-timing`

Use the `--profile-timing` flag to output detailed execution timing and memory usage tables at the end of a run.

```bash
quivra -c config.yaml --profile-timing
```

This generates two tables:
1.  **Data Source Setup Timing**: Time spent configuring and initializing data sources (e.g., schema inference, file listing).
2.  **Task Execution Timing**: Time taken to execute each analysis task, including data slicing and metric computation.

It also includes a **Mem Delta (MB)** column, showing the change in resident memory usage (RSS) during the task execution. This helps identify memory-intensive tasks or likely leaks.

### `--explain`

To debug query performance, use the `--explain` flag. This prints the optimized query plan that Polars will execute for each data source.

```bash
quivra -c config.yaml --explain
```

Look for:
-   `projection_pushdown`: Are unused columns being excluded early?
-   `predicate_pushdown`: Are filters being pushed to the scan level?
-   `streaming`: Is the streaming engine being used (if enabled)?

## Benchmarking

Use the scripts in `benchmarks/` to track performance over time.

Recommended workflow:
1. Generate deterministic synthetic datasets
2. Run benchmarks on an idle machine
3. Save results for comparison

## When to Collect

Collect at clear boundaries:
- Emitting final results to JSON/CSV/Markdown/Parquet
- Debugging / interactive exploration

If you need to debug intermediate state without committing to a full `.collect()`, consider temporarily sampling:

```python
preview = lf.fetch(100)
```

(Note: `fetch()` still executes, but limits output rows.)

## Notes

Performance is workload-dependent. If you observe a regression:
- Re-run with the same dataset + config
- Check for new `.collect()` calls inside per-column/per-group loops
- Profile with `cProfile`/`py-spy` and confirm IO vs CPU bottlenecks

---

## See Also

- [README](../README.md) - Project overview
- [GETTING_STARTED.md](GETTING_STARTED.md) - Setup guide
- [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md) - Configuration reference

## Parallel Execution

Quivra supports parallel execution of tasks and metrics to speed up processing on multi-core systems.

### CLI Usage

Use the `--parallel` flag to enable parallel execution.

```bash
quivra -c config.yaml --parallel
```

By default, this uses all available CPU cores. You can limit the number of workers using the `--workers` (or `-j`) flag:

```bash
quivra -c config.yaml --workers 4
```

Note: Setting `--workers > 1` automatically enables parallel mode.

### Implementation Details

Quivra uses Python's `ProcessPoolExecutor` when parallel mode is enabled. This ensures that:
- Metrics involving custom Python code (outside of Polars native expressions) run in separate processes to bypass the Global Interpreter Lock (GIL).
- Data ingestion and metric evaluation logic is distributed across workers.

However, since Polars itself is heavily multi-threaded for query execution, parallelizing at the task level might contend for CPU resources if tasks are purely SQL/Polars-expression based.
- **Recommended**: Use parallel execution when running *many* independent Analysis Tasks, or when using custom Python-based metrics.
- **Monitor**: Check CPU usage. If system load is too high, reduce `--workers`.

### Controlling Polars Thread Pool

Polars uses a global thread pool for parallel execution of queries. You can control this via environment variables:

```bash
# Limit Polars to 4 threads (default: number of CPU cores)
export POLARS_MAX_THREADS=4

# Run quivra with limited threading
POLARS_MAX_THREADS=4 quivra -c config.yaml
```

**When to limit threads:**
- **Shared systems**: On shared servers, limit threads to avoid starving other processes
- **Memory constraints**: Fewer threads = lower peak memory usage
- **Nested parallelism**: When using `--parallel` with ProcessPoolExecutor, you may want to limit per-process threads to avoid over-subscription (e.g., 8 workers × 8 threads/process = 64 simultaneous threads)

**Additional Polars environment variables:**
- `POLARS_VERBOSE=1`: Enable verbose query logging
- `POLARS_FMT_TABLE_CELL_LIST_LEN`: Control list display length in output

## Data Sampling

Quivra supports automatic data sampling to drastically speed up development and debugging on large datasets. When sampling is enabled, Quivra only loads a subset of your data, allowing you to iterate on metrics and configurations in seconds rather than minutes.

### Data Sampling Optimization

In **Random** sampling mode, Quivra uses a deterministic hash-based filtering technique to avoid materializing the full dataset.
Instead of `df.collect().sample()`, it executes:

```python
df.filter((pl.col("row_index").hash() % modulus) < threshold)
```

This ensures that:
- Sampling happens lazily during the scan.
- Memory usage remains low even for large datasets.
- Results are deterministic given the same seed.

Note: This approach performs a full data scan to compute the hash, but is significantly more memory-efficient than eager sampling. For instant results at the cost of bias, use **Head** sampling strategy.

## Performance Audit Notes

This section documents findings from performance audits of the codebase.

### `.collect()` Calls in Scopes (Audited)

The following `.collect()` calls in `src/quivra/scopes/` are **intentional and necessary**:

**strategies.py:**
- Lines 474, 636, 730: Collecting unique group keys for iteration - required to iterate over groups
- Line 666: Extracting y series for predictor-target correlation metrics
- Line 793: Sampling requires an eager DataFrame (Polars limitation)
- Line 896: Getting timestamp min/max bounds for windowing

**helpers.py:**
- Line 75, 153: Collecting unique IDs/groups for iteration
- Line 180: Extracting y series for impact analysis

**Rationale**: These collects are at iteration boundaries where we need concrete values to loop over. The sliced DataFrames yielded back remain lazy.

### Predicate and Projection Pushdown (Verified)

All `scan_*` functions in Polars have pushdown optimizations **enabled by default**:
- `predicate_pushdown` - filters pushed down to scan
- `projection_pushdown` - column selection pushed down to scan

Quivra's loaders in `src/quivra/ingest/` use default parameters, meaning pushdown is active:
- `csv.py`: `pl.scan_csv()`
- `parquet.py`: `pl.scan_parquet()`
- `jsonl.py`: `pl.scan_ndjson()`
- `arrow.py`: `pl.scan_ipc()`
- `tsv.py`: `pl.scan_csv(separator="\t")`

**Example**: When you specify `cols` in a source config, Polars only reads those columns:
```
# Query plan shows projection pushdown
Csv SCAN [/data/large.csv]
PROJECT 2/50 COLUMNS  # Only 2 columns read from disk
```

No explicit `columns` parameter is needed at the loader level - Polars' lazy evaluation handles this automatically when `.select()` is applied downstream.

### Empty Check Optimization (Applied)

Replaced inefficient pattern:
```python
# Before (materializes a row)
data_slice.limit(1).collect().is_empty()

# After (only computes count)
data_slice.select(pl.len()).collect().item() == 0
```

This avoids materializing any actual data rows when checking for empty frames.

### `.to_list()` and `.to_dicts()` Calls (Audited)

Audit of all `.to_list()` and `.to_dicts()` calls in `src/` (28 total):

**Necessary Uses - Iteration/Keys:**
- `scopes/strategies.py` (lines 482, 644, 739): Extracting group/partition keys for iteration
- `scopes/strategies.py` (line 938): Converting window configs to Python dicts for iteration

**Necessary Uses - Output/Serialization:**
- `output/plugins.py` (line 23): JSON output requires Python dicts
- `api.py` (line 60): Public API returns Python dicts
- `cli/watch.py` (line 200): CLI display needs Python data
- `validation/converter.py` (line 63): Converting to validation format

**Necessary Uses - Display/Sampling:**
- `profile/core.py` (line 40): Sample values for profiler display
- `profile/analyzers/string.py` (line 22): Top value counts for display
- `infer/engine.py` (line 51): Sample values for type inference
- `infer/enums.py` (lines 41, 44): Enum value extraction

**Necessary Uses - Python Logic:**
- `metrics/validity/patterns.py` (line 97), `metrics/validity/sets.py` (line 66),
  `metrics/validity/types.py` (line 75): Regex matching, set membership and type
  detection require Python. (These moved out of the pre-split
  `metrics/validity_checks.py`, which is now a 41-line re-export shim; the old
  line numbers 56/146/235 pointed past the end of it.)
- `metrics/string_checks.py` (line 153): Python string validation
- `metrics/cross_table.py` (lines 205, 351, 643, 798, 1083, 1090): Orphan/violation reporting
- `metrics/consistency_checks.py` (line 53): Diff result extraction

**Conclusion**: All `.to_list()` and `.to_dicts()` calls are necessary. They occur at:
1. Iteration boundaries (need concrete values to loop)
2. Output/serialization (need Python objects for JSON)
3. Python-based logic (regex, type checking, etc.)
4. Display/sampling (user-facing output)

### List Append Loop Optimization (Applied)

Converted several `for` loop with `.append()` patterns to list comprehensions:

- `scopes/strategies.py`: Column filtering with pattern matching
- `config/utils.py`: Metric extraction from task config
- `ingest/utils.py`: Duplicate and problematic column detection

This is a micro-optimization (marginal performance gain) but improves code readability and follows Pythonic idioms.

### Logger.debug Hot-Path Audit (Completed)

Audited 91 `logger.debug()` calls across `src/quivra/`. Key findings:

**The Problem**: Python f-strings are **always evaluated** even when debug logging is disabled:
```python
# This evaluates the f-string even at INFO level!
logger.debug(f"Processing {len(expensive_list)} items")
```

**The Solution**: Use `isEnabledFor()` guards or `%` formatting:
```python
# Guard expensive debug calls
if logger.isEnabledFor(logging.DEBUG):
    logger.debug("Processing %d items", len(expensive_list))
```

**Optimized Hot Paths**:
- `evaluator.py`: Guarded 4 debug calls in `_execute_metric()` (runs per metric)
- `scopes/strategies.py`: Guarded 2 debug calls in group/partition loops

**Left As-Is** (startup/error paths - not hot):
- `metric_loader.py` (17 calls): Module loading at startup
- `resources.py` (14 calls): Context management
- `registry.py` (4 calls): Metric registration
- All error/warning paths: Rarely executed

**Recommendation**: For new code, use `%` formatting or guards for any debug call inside loops.

### Sampling Strategies

Quivra offers multiple strategies for different use cases:

*   **Head**: (Default) Takes the first $ rows. Fastest method, akin to `LIMIT N`. Ideal for schema checks and simple validation.
*   **Tail**: Takes the last $ rows. Useful for checking recent data in appended files.
*   **Random**: Takes a random sample of $ rows. Better for statistical representativeness, but slightly slower as it requires a full scan or reservoir sampling.
*   **Stratified**: (Advanced) Takes samples proportional to a specific column's distribution. Requires `stratify_col`. Useful when checking metrics on low-cardinality groups.

### Enabling Sampling

#### CLI Flags (Quickest)

You can enable sampling directly from the CLI without modifying your config:

```bash
# Use default head sampling (1000 rows)
quivra -c config.yaml --sample

# Customize sample size
quivra -c config.yaml --sample --sample-size 5000
```

#### Configuration (Permanent)

For persistent sampling (e.g., in a `dev` profile), enable it in your YAML:

```yaml
runtime:
  sampling:
    enabled: true
    strategy: random
    size: 2000
    seed: 42  # For deterministic results
```

#### Per-Source Configuration

You can also override sampling settings for specific large sources:

```yaml
sources:
  - name: heavy_transactions
    sampling:
      strategy: tail
      size: 100
    files: ...
```

### Performance Implications

*   **Head/Tail**: Extremely fast on Parquet/Arrow sources as they support efficient slicing. CSVs may still require parsing up to the limit.
*   **Random**: May trigger a full file read depending on the file format and engine optimization.
*   **Determinism**: Always set a `seed` if you need reproducible checks (e.g., in CI).

## Filter & Projection Pushdown

Quivra automatically optimizes data loading by pushing filters and column selection down to the source.

### Column Projection (`cols`)

When defining a data source, specify only the columns you need using the `cols` field.

```yaml
datasets:
  - name: transactions
    files:
      - alias: main
        path: data/transactions.parquet
        cols: ["id", "amount", "date"]  # Only these cols are read/decoded
```

**Benefits**:
- **IO Reduction**: Only required column chunks are read from disk/network.
- **Memory**: Drastically reduces memory footprint for wide tables.
- **Database**: Translates to `SELECT id, amount ...` instead of `SELECT *`, saving bandwidth.

### Row Filtering (`row_filter`)

You can filter rows at the source level using `row_filter`.

```yaml
datasets:
  - name: active_users
    files:
      - alias: users
        path: data/users.parquet
        row_filter: "status = 'active' AND age > 18"
```

**Benefits**:
- **Parquet/Arrow**: Uses statistics (min/max) to skip entire row groups.
- **Database**: Injects `WHERE status = 'active' ...` into the SQL query, leveraging db-side indexes.

**Compatibility**:
- Supports Polars SQL expression syntax (e.g., `col("a") > 5` or simple SQL `a > 5`).
- Works across Parquet, CSV, JSON, and SQL Databases.

### Tree Formats (JSON, XML)

- **JSONL (NDJSON)**: Fully supports filter and projection pushdown (Lazy interaction).
- **Standard JSON & XML**: These parsed eagerly. `row_filter` and `cols` are applied immediately after loading into memory.
  - For huge XML files, consider converting to Parquet first if memory is an issue.
  - **XML Note**: You can use `xpath` in your source config to select specific nodes before they are loaded into the DataFrame.

### Streaming JSON (ijson)

For large JSON files (100MB+), Quivra supports streaming via `ijson` with the high-performance `yajl2_c` backend.

**Installation**:
```bash
pip install quivra[streaming]
```

**Usage**: Specify `json_prefix` in your source config to enable streaming:

```yaml
datasets:
  - name: large_data
    files:
      - alias: events
        path: data/huge_events.json
        json_prefix: "data.events.item"  # Path to array items
```

**How `json_prefix` works**:
- `"item"` - Top-level array: `[{...}, {...}]`
- `"data.item"` - Nested array: `{"data": [{...}, {...}]}`
- `"response.results.item"` - Deeply nested: `{"response": {"results": [...]}}`

**Automatic streaming**: Files exceeding `QUIVRA_JSON_STREAMING_THRESHOLD` (default: 100MB) will automatically attempt streaming if `ijson` is installed. Quivra will try to infer the prefix, but explicit configuration is recommended.

**Environment variables**:
- `QUIVRA_JSON_STREAMING_THRESHOLD`: File size threshold in bytes (default: 104857600 = 100MB)
- `QUIVRA_JSON_STREAMING_BATCH_SIZE`: Items per batch (default: 10000)

**Performance characteristics**:
- Memory: O(batch_size) instead of O(file_size)
- Speed: ~10x faster than pure Python with `yajl2_c` backend
- Filters: Applied lazily on the resulting LazyFrame

## Metric Computation Batching

Quivra (v0.3+) includes an advanced query optimizer that fuses multiple metrics into a single execution pass using `polars` expressions (vertical fusion).

### How it works

When multiple compatible metrics (e.g., `mean`, `max`, `null_percentage`, `percentile`) are applied to the same data slice (same column and filter context), Quivra combines them into a single Polars `select([expr1, expr2, ...])` operation.

**Without Batching (Sequential)**:
```python
# Pseudo-code
for metric in metrics:
    df.select(metric.expression).collect()  # N scans
```

**With Batching (Fused)**:
```python
# Pseudo-code
exprs = [m.expression for m in metrics]
df.select(exprs).collect()  # 1 scan
```

This avoids scanning the dataset multiple times and leverages Polars' ability to compute multiple aggregates in parallel.

### Performance Impact

Benchmarks on 2 million rows with 8 metrics per column show significant speedups:

| Mode       | Duration | Speedup |
|------------|----------|---------|
| Sequential | 1.53s    | 1x      |
| Batched    | 0.23s    | ~6.5x   |

### Configuration

Batching is enabled by default. To disable it (e.g., for debugging or if a custom metric requires isolation), use:

```bash
quivra -c config.yaml --validate --no-batch-metrics
```
