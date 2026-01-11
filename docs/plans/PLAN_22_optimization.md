# Plan: Phase 22 Optimizations

**Tasks**:
1.  **22.11.2**: Add lazy log message formatting (Medium)
2.  **22.10.2**: Cache inferred schemas to avoid re-inference (Medium)
3.  **22.1.6**: Add performance regression test for scope iteration (Medium)

## 22.11.2: Lazy Log Message Formatting

**Goal**: Avoid string interpolation overhead in logging calls when the log level is not enabled.
**Current State**: Many log calls likely use f-strings (e.g., `logger.debug(f"Processing {count} rows")`). This evaluates the string even if DEBUG is off.
**Target State**: Use `%` formatting (e.g., `logger.debug("Processing %s rows", count)`).

**Implementation Plan**:
1.  Search for `logger.debug(f"`, `logger.info(f"`, etc. in `src/quivra`.
2.  Replace high-frequency occurrences (loops, hot paths) with lazy formatting.
3.  Verify no behavior change.

## 22.10.2: Schema Caching

**Goal**: Avoid costly `infer_schema` operations when loading data that hasn't changed.
**Current State**: `src/quivra/ingest/*` likely infers schema on every load (polars `scan_csv` etc usually does this fast, but validation might be doing extra work).
**Target State**:
*   Implement `src/quivra/schema_cache.py`.
*   Key: Hash of file path + mtime + file size (+ config hash?).
*   Storage: Local JSON/Pickle file in `.quivra/cache/schemas/`.
*   Logic:
    *   Before ingest: Check cache.
    *   If hit: Load schema.
    *   If miss: Infer, save to cache.

**Design**:
*   `SchemaCache` class.
*   `get(path: Path) -> Optional[Schema]`
*   `put(path: Path, schema: Schema)`
*   Integration points: `src/quivra/ingest/core.py` or specific loaders.

## 22.1.6: Scope Performance Regression Test

**Goal**: Ensure scope iteration (e.g., GroupedColumnIterativeScope) doesn't degrade.
**Current State**: No explicit perf tests.
**Target State**:
*   `tests/unit/test_scope_perf.py`.
*   Use `pytest-benchmark` if available, or simple timing assertions.
*   Fixture: Large DataFrame (100k-1M rows).
*   Test: Measure time to iterate 100 partitions. Fail if > threshold (soft) or just report.

**Implementation Plan**:
1.  Create `tests/unit/test_scope_perf.py`.
2.  Setup a `pytest` marker for `performance` (to skip in normal runs if slow).
3.  Implement test case.
