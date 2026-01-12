# Plan: Result Persistence and Historical Trends

**Phase**: 23.9
**Owner**: A2
**Status**: Planning

## Objective
Implement a system to persist validation results to a SQLite database and enable historical trend analysis (e.g., comparing current run against a baseline or previous runs).

## Scope
1.  **Storage**: Design a SQLite schema to store runs and metric results.
2.  **Tracking**: Implement a `ResultStore` to save results after a run.
3.  **Analysis**: Implement queries to retrieve "baseline" metrics (e.g., avg of last N runs, specific run ID).
4.  **Integration**: Add CLI flags (`--store-results`, `--compare-to-baseline`) and configuration options.
5.  **Reporting**: Display trend comparisons in the output (CLI/JSON).

## Schema Design (SQLite)

```sql
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY,       -- UUID or Timestamp-based ID
    timestamp DATETIME,            -- Execution time
    config_hash TEXT,              -- Hash of the configuration (to detect changes)
    metadata JSON,                 -- User metadata / environment info
    status TEXT,                   -- success, failure, partial
    duration_ms INTEGER
);

CREATE TABLE metric_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    source_name TEXT,
    metric_name TEXT,
    column_name TEXT,              -- NULL for table-level metrics
    metric_value REAL,             -- Numeric value for trending
    metric_value_str TEXT,         -- String representation for non-numeric
    attributes JSON,               -- Additional metric attributes (thresholds used, etc.)
    passed BOOLEAN,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);

CREATE INDEX idx_projections ON metric_results(run_id, source_name, metric_name, column_name);
```

## Implementation Plan

### 1. `ResultStore` Class (`src/quivra/history/store.py`)
- Methods:
  - `init_db(path)`: Create tables if not exist.
  - `save_run(run_info, results)`: Transactional save.
  - `get_baseline_metrics(source, metric, column, limit=5)`: Fetch avg/stddev or last value.
  - `get_run(run_id)`: Fetch specific run.

### 2. Configuration
- Add to `RootConfig` / CLI:
  - `--store-results`: Boolean flag to enable saving.
  - `--db-path`: Path to SQLite DB (default: `.quivra/history.db`).
  - `--baseline`: Strategy for comparison (e.g., `previous`, `avg:5`).

### 3. Pipeline Integration
- In `pipeline_executor.py`:
  - If storage enabled, instantiate `ResultStore`.
  - After validation, call `store.save_run()`.
  - Before/During validation (if baseline enabled):
    - Fetch baseline values.
    - (Maybe) Inject baseline into `MetricContext` or `Evaluator`? 
    - *Alternative*: Calculate diffs AFTER evaluation as a post-processing step. "Trend Analysis" is likely a reporting feature, not necessarily a failure condition (unless "drift" metric is used).
    - Let's keep it simple: **Post-processing comparison**.
    - If `--compare-to-baseline` is set, we augment the result object with "change from baseline".

### 4. CLI Output
- Update `RichFormatter` (CLI output) to show trend arrows ($\uparrow$, $\downarrow$) or deltas.

## Files to Create/Modify
- `src/quivra/history/`: New package.
- `src/quivra/history/store.py`: storage logic.
- `src/quivra/history/models.py`: schema definitions.
- `src/quivra/cli/main.py`: Add flags.
- `src/quivra/pipeline_executor.py`: Integrate storage hook.
- `docs/FEATURES.md`: Logic documentation.

## Risks
- **Concurrency**: SQLite locking if multiple pipelines run in parallel sharing the same DB. (Use WAL mode, `timeout` retry).
- **Performance**: Storing millions of column metrics. (Batch inserts, transaction grouping).
- **Schema Evolution**: What if metric definitions change? (Store metric definition hash or loose coupling).

## Verification
- Unit tests for DB operations.
- Integration test running a pipeline twice and verifying 2nd run has history.
