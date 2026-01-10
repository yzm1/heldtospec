# ADR 0026: Parallel Execution Strategy

**Status**: Accepted  
**Date**: 2026-01-10  
**Deciders**: A1, A2  
**Technical Story**: Enable concurrent execution of validation tasks to improve performance on multi-core systems

## Context

Quivra's evaluation pipeline processes data sources and runs metrics sequentially by default. For workloads with:
- Multiple independent data sources
- Large datasets requiring expensive metrics
- I/O-bound operations (remote file loading, database queries)

Sequential execution leaves CPU cores idle and increases total runtime. Users need parallelization to achieve acceptable performance on multi-source or compute-intensive validations.

## Decision

We will implement **optional parallel execution** with the following design:

### 1. Library-First Design
The core library accepts an optional `concurrent.futures.Executor` instance, keeping parallelism strategy under user control:

```python
from concurrent.futures import ProcessPoolExecutor
from quivra import load_config, execute_pipeline

config = load_config("config.yaml")
with ProcessPoolExecutor(max_workers=4) as executor:
    results = execute_pipeline(config, executor=executor)
```

### 2. CLI Integration
CLI provides convenient flags for common patterns:

```bash
quivra run config.yaml --parallel --workers 4
```

**Flag Behavior**:
- `--parallel`: Enables parallel execution (defaults to CPU count)
- `--workers N`: Sets explicit worker count
- If omitted: Sequential execution (current behavior)

### 3. Parallelization Strategy

**What Runs in Parallel**:
1. **Data Source Loading**: Independent sources load concurrently
2. **Metric Evaluation**: Metrics within a scope can run in parallel if safe
3. **Output Writing**: Results write to different files concurrently

**What Remains Sequential**:
1. **Within-scope metric ordering**: Metrics with dependencies run in order
2. **Cross-source joins**: Join operations require both sources loaded first
3. **Stateful metrics**: Metrics with shared state (rare) run sequentially

**Executor Choice**:
- **ProcessPoolExecutor**: Default for CPU-bound work (metric computation)
- **ThreadPoolExecutor**: Available for I/O-bound work (remote loading)
- User can provide custom executor for advanced control

### 4. Polars Thread Management

**Challenge**: Polars uses its own thread pool (`POLARS_MAX_THREADS`). Running 4 Polars-heavy processes with 8 threads each = 32 threads contending for 8 cores.

**Solution**: Auto-adjust Polars threads when parallelism is enabled:

```python
if workers > 1:
    polars_threads = max(1, os.cpu_count() // workers)
    os.environ["POLARS_MAX_THREADS"] = str(polars_threads)
```

**User Override**: `--polars-threads` flag allows manual control

### 5. Progress Reporting

Parallel execution complicates progress bars (multiple workers updating concurrently). Solution:
- Use `rich.progress.Progress` with thread-safe task updates
- Each worker reports completion via thread-safe callback
- Main thread renders progress bar

## Consequences

### Positive
- **Performance**: 2-4x speedup on multi-core systems with independent sources
- **Scalability**: Handles large-scale validations more efficiently
- **Library-First**: Users have full control over parallelism strategy
- **Backward Compatible**: Sequential execution remains default

### Negative
- **Complexity**: Parallel code is harder to debug
- **Memory Overhead**: Multiple workers duplicate memory (ProcessPoolExecutor)
- **Thread Contention**: Incorrect Polars thread settings can degrade performance
- **Pickling Constraints**: Custom metrics must be pickle-able for ProcessPoolExecutor

### Neutral
- **Trade-off**: Parallelism helps CPU-bound metrics but adds overhead to I/O-bound tasks
- **User Education**: Users must understand when parallelism helps vs hurts

## Alternatives Considered

### 1. Always Parallel (No Flag Required)
**Pros**: Zero configuration, automatic speedup  
**Cons**: Unpredictable behavior, hard to debug, breaks determinism

**Decision**: Rejected - Explicit opt-in gives users control

### 2. Async/Await with asyncio
**Pros**: Lower memory overhead than multiprocessing  
**Cons**: Polars is synchronous, limited benefit for CPU-bound work, complex integration

**Decision**: Rejected - Polars isn't async-native, minimal benefit

### 3. Dask/Ray Integration
**Pros**: Distributed execution, advanced scheduling  
**Cons**: Heavy dependencies, over-engineering for common use case

**Decision**: Rejected - `concurrent.futures` is sufficient for most workloads

### 4. Parallel-Only Mode (Remove Sequential)
**Pros**: Simplifies code, one code path  
**Cons**: Breaks determinism, increases resource usage for small validations

**Decision**: Rejected - Sequential mode is valuable for debugging and small workloads

## Related ADRs
- [0001: Use Polars](0001-use-polars.md) - Threading model
- [ADR 0011: Project Non-Goals](0011-project-non-goals.md) - Scope limitations
- [PERFORMANCE.md](../PERFORMANCE.md) - Optimization guidance

## Implementation Details

### Parallelization Points

1. **Source Loading** (`src/quivra/ingest/__init__.py`):
```python
def load_sources(sources, executor=None):
    if executor:
        futures = {executor.submit(load_source, src): src for src in sources}
        return {src: future.result() for future, src in futures.items()}
    else:
        return {src: load_source(src) for src in sources}
```

2. **Metric Evaluation** (`src/quivra/evaluator.py`):
```python
def evaluate_metrics(df, metrics, executor=None):
    if executor and all(m.parallel_safe for m in metrics):
        futures = [executor.submit(eval_metric, df, m) for m in metrics]
        return [f.result() for f in futures]
    else:
        return [eval_metric(df, m) for m in metrics]
```

3. **CLI Configuration** (`src/quivra/cli/main.py`):
```python
if args.parallel:
    workers = args.workers or os.cpu_count()
    adjust_polars_threads(workers)
    with ProcessPoolExecutor(max_workers=workers) as executor:
        results = execute_pipeline(config, executor=executor)
else:
    results = execute_pipeline(config)
```

## Testing Strategy

1. **Unit Tests**: Verify executor is used when provided
2. **Integration Tests**: Compare parallel vs sequential results (must match)
3. **Performance Tests**: Benchmark speedup on multi-source workload
4. **Regression Tests**: Ensure sequential mode behavior unchanged

## Documentation Requirements

1. **PERFORMANCE.md**: Document when to use `--parallel`, thread tuning, pickling requirements
2. **LIBRARY_USAGE.md**: Show executor usage examples
3. **CLI.md**: Document `--parallel`, `--workers`, `--polars-threads` flags
4. **DEBUGGING.md**: Explain parallel debugging challenges

## Implementation Status
- [x] Core library accepts `executor` parameter
- [x] CLI flags: `--parallel`, `--workers`
- [x] Polars thread auto-adjustment
- [x] Progress reporting integration
- [x] Documentation in PERFORMANCE.md
- [ ] Integration tests for result equivalence
- [ ] Performance benchmarks

## Notes

**Design Philosophy**: Parallelism is an **optimization**, not a feature. Default behavior (sequential) must remain simple and debuggable. Users opt into complexity when performance matters.

**Performance Guidance**: Parallel execution helps most when:
- 3+ independent sources
- Expensive metrics (percentiles, regex matching, complex aggregations)
- Remote data sources (S3, HTTP, databases)

Parallel execution may hurt when:
- Single small source
- Simple metrics (null_count, row_count)
- Local CSV files under 10MB

Users should profile before parallelizing.
