# ADR 0026: parallel execution strategy

**Status**: Accepted (implemented; aligned 2026-08-25)
**Date**: 2026-01-10  
**Deciders**: maintainer  
**Technical Story**: Optional concurrent source loading and slice evaluation

## Context

Datasets may contain multiple independent files, and scopes such as
`per_group`, `windowed`, or `partitioned` may produce many independent slices.
Executing those units sequentially can leave CPU and I/O capacity idle.

Polars already parallelizes query operations internally. HeldToSpec-level
parallelism must therefore remain optional, deterministic, and explicit about
where it applies.

## Decision

Provide process-pool execution through the CLI:

```bash
# Use the detected CPU count
heldtospec -c config.yaml --parallel

# Use exactly four workers; workers > 1 also enables parallel mode
heldtospec -c config.yaml --workers 4
```

Sequential execution remains the default.

### Parallelization boundary

When an executor is active, HeldToSpec submits:

1. independent file/database loads within one dataset; and
2. independent slices yielded by one analysis task.

Datasets themselves, analysis tasks, joins, document checks, and configured
outputs remain ordered and sequential. Metric expressions inside a slice may
also use the separate batching optimization from ADR-0028.

Futures are consumed in submission order. Scheduling may change completion
time, but public metric-record order remains identical to the sequential run.

### Process safety

The CLI uses `ProcessPoolExecutor` with Python's `spawn` context. Forking a
process after Polars has initialized native worker threads can deadlock; spawn
starts a clean interpreter instead.

A spawned worker has an empty metric registry, so its initializer repeats
metric discovery with the resolved `RootConfig`. This includes installed entry
points and modules named by `metric_packages`.

Low-level Python callers may pass an `Executor` to `run_pipeline`,
`PipelineExecutor`, `build_dataset`, or evaluator helpers. These are advanced
internal APIs rather than the stable `heldtospec.validate()` surface. A caller
providing its own process pool is responsible for a safe start method and for
initializing custom metrics in each worker. Thread pools do not need a copied
registry.

### Polars threads

`--polars-threads N` sets `POLARS_MAX_THREADS` for each worker. When parallel
mode uses more than one worker and no explicit value is supplied, HeldToSpec
divides the detected CPU count across workers as a conservative anti-
oversubscription heuristic.

### Progress, cancellation, and errors

Workers return results to the parent process. The parent renders progress,
checks cancellation and timeout state while consuming futures, and converts a
worker exception into the same evaluator error contract used by sequential
execution.

## Consequences

### Positive

- Independent loads and slices can use multiple cores or overlap I/O.
- Sequential and parallel record ordering is stable.
- Spawn avoids native-thread fork deadlocks.
- Worker initialization supports built-in, entry-point, and configured metric
  modules.

### Negative

- Spawn startup and serialization add overhead.
- Polars `LazyFrame` slices and configuration must cross process boundaries.
- Extra processes multiply baseline memory use.
- Small jobs and already well-parallelized Polars queries may be slower.

## Alternatives considered

### Always parallel

Rejected. Overhead and debugging cost are workload-dependent.

### Async/await

Rejected for metric execution. Polars and custom metric callables are
synchronous; asyncio does not parallelize CPU work.

### Use Dask or Ray

Rejected for core. Distributed scheduling would add a large dependency and a
new execution model.

### Fork-based process pools

Rejected. Forking a process with active native Polars threads can hang the
validation indefinitely.

## Verification

Unit tests exercise parallel source loading, partial-failure behavior,
parallel slice evaluation, and worker errors. A subprocess regression test
runs the real CLI sequentially and with a two-worker spawned pool, asserts
completion within a timeout, and compares stable result fields byte for byte.

## References

- [Performance guide](../PERFORMANCE.md)
- [CLI reference](../CLI.md)
- [ADR-0028: Metric batching](0028-metric-batching.md)
