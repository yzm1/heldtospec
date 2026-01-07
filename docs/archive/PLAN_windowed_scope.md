# Planning Document: Windowed Scope (Phase 15.4)

## Objective
Implement a `windowed` scope that allows metrics to be evaluated over rolling or tumbling time windows (e.g., "check completeness every hour").

## Current Architecture
- **Evaluator**:
    1. Resolves `ViewStrategy` based on `scope`.
    2. Calls `strategy.apply(df, config) -> LazyFrame`.
    3. Calls `metric(view_df) -> MetricResult`.
- **ViewStrategy**: Returns a single `LazyFrame`.

## Challenge
Windowed evaluation implies running the metric multiple times (once per window) or using a metric implementation that supports grouped execution. Since Quivra metrics are arbitrary Python functions (some using Polars, some using Python iteration), we cannot easily "vectorize" them over windows using `group_by_dynamic` without changing the metric interface.

## Proposed Solution: Iterative Execution

We will modify the `Evaluator` and `ViewStrategy` interface to support "Partitioned Views".

### 1. ViewStrategy Interface Update
Currently: `apply(df, config) -> LazyFrame`
New: `apply(df, config) -> Union[LazyFrame, Iterator[Tuple[dict, LazyFrame]]]`

If the strategy returns an iterator, the Evaluator will loop over it.
The `dict` in the tuple contains metadata about the partition (e.g., `{"window_start": "...", "window_end": "..."}`).

### 2. WindowedStrategy Implementation
- **Parameters**: `timestamp_col`, `window_size`, `step` (optional, default=size).
- **Logic**:
    1. Determine the global min/max timestamp (requires collection).
    2. Generate a list of time ranges.
    3. Yield `(metadata, df.filter(col.is_between(start, end)))` for each range.

### 3. Evaluator Update
- Check if `view_df` is an iterator.
- If yes:
    - Iterate.
    - Run metric on each slice.
    - Collect results.
    - Aggregate results into a single `MetricResult`?
        - `value`: Minimum score (worst window)? Or Average?
        - `details`: List of `{window: ..., score: ...}`.
        - `metadata`: `{"worst_window": ...}`.

### 4. Configuration
```yaml
analysis_tasks:
  - metric: completeness
    scope: windowed
    scope_config:
      timestamp_col: created_at
      window_size: 1h
      step: 1h
```

## Pros/Cons
- **Pros**: Works with ALL existing metrics without modification.
- **Cons**: Expensive (multiple passes over data, or at least multiple query plans). For large datasets, this might generate many queries.
- **Optimization**: For SQL backends (future), this generates many queries. For Polars, it builds many LazyFrames.

## Alternative: Grouped Metric Execution
- Modify metrics to accept `group_by` context.
- Hard to retrofit all metrics.

## Decision
Go with **Iterative Execution** for flexibility and compatibility.

## Tasks
1.  Modify `ViewStrategy` protocol to support iterators.
2.  Implement `WindowedStrategy` in `src/quivra/views/strategies.py`.
3.  Update `Evaluator` to handle iterators and aggregate results.
4.  Add `window_size` / `window_unit` to config models (Phase 15.6).
