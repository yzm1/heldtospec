# 28. Metric Computation Batching Strategy

Date: 2024-10-24
Status: Accepted

## Context

At the time of this decision, HeldToSpec evaluated metrics sequentially. For a
given column, if a user requested `mean`, `max`, `min`, and `null_count`, the
evaluator iterated through each metric spec, resolved the metric function, and
executed it.

Most basic metrics are implemented as:
```python
def __call__(self, df: pl.LazyFrame) -> MetricResult:
    return MetricResult(value=df.select(pl.col(col).mean()).collect().item())
```

This causes Polars to execute a separate query plan for each metric. While Polars is fast, the overhead of multiple passes (or even just multiple graph optimizations and allocations) adds up, especially on large datasets or when checking hundreds of columns.

Polars supports "Vertical Fusion" or simply selecting multiple expressions in one context:
```python
df.select(
    [
        pl.col("a").mean().alias("mean"),
        pl.col("a").max().alias("max"),
        pl.col("a").null_count().alias("nulls"),
    ]
).collect()
```
This allows Polars to scan the data once and compute all aggregates in parallel.

## Decision

We will introduce a `BatchableMetric` capability to the metric registry and interface.

### 1. Metric Interface Extension
Metrics can optionally implement a method (or be decorated) to indicate they can provide a raw Polars Expression.

Proposed Mixin/Protocol:
```python
class BatchableMetric(Protocol):
    def expression(self, col: str | None = None, **params) -> pl.Expr:
        """Returns the polars expression to compute the metric."""
        ...
```

> **Note.** The parameter is `col`, not `col_name`. The evaluator calls
> `metric_callable.expression(col=col_name, **params)`, so a metric declaring
> `col_name` raises `TypeError` at execution time. This is easy to get wrong
> because `BatchableMetric` is `runtime_checkable`, and `isinstance()` against
> a `Protocol` verifies only that a method of that *name* exists - it never
> checks the signature, so an incompatible metric still reports `True`.
> See `src/heldtospec/batching.py` and all implementations in
> `src/heldtospec/metrics/basic_stats.py`.

### 2. Evaluator Refactoring
The `_evaluate_iterative_column_metrics` function in `src/heldtospec/evaluator.py` will be updated to:
1.  Group metrics for a column into "Batchable" and "Non-Batchable".
2.  For Batchable metrics:
    - Construct a list of expressions: `[m.expression(col_name) for m in batch]`
    - Execute `current_slice.select(exprs).collect()`
    - Map the results back to `MetricResult` objects.
3.  For Non-Batchable metrics:
    - Execute sequentially as before.

### 3. Metric Registration
Reference metrics (Basic Stats, Completeness) will be updated to support this interface.
We will add `can_batch=True` metadata to the `MetricMetadata` in `registry.py` or infer it from the presence of the `expression` method.

## Consequences

### Positive
- **Performance**: Significant reduction in overhead for standard profiling tasks.
- **Resource Usage**: Reduced memory pressure by sharing scans.
- **Modernization**: Aligns better with Polars' idiomatic usage.

### Negative
- **Complexity**: Evaluator logic becomes more complex (splitting batchable/non-batchable).
- **Error Handling**: A failure in one batched metric calculation might crash the whole batch. We need to handle this (e.g. if one expression fails). 
  - *Mitigation*: If the batch fails, fallback to sequential execution to isolate the error.

### Neutral
- Existing custom metrics utilizing the `call(df)` interface will continue to work without modification.

## Implementation Status

Implemented. `src/heldtospec/batching.py` defines the protocol, metric registration
infers `can_batch` from a callable `expression` method, and
`src/heldtospec/evaluator.py` executes compatible expressions together. Metrics
without an expression continue sequentially. A failed batch is retried as
individual metric executions so one incompatible expression does not hide the
other results.

Batching is enabled by default in both sequential and parallel execution. The
CLI's `--no-batch-metrics` option disables it for diagnostics and custom-metric
compatibility testing. The repository performance suite benchmarks batched and
sequential execution.
