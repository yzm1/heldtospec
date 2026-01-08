# Plan: Integrate Managed Resources into Data Loaders

**Task ID**: 17.18.13  
**Complexity**: High  
**Priority**: Should  
**Owner**: A1  
**Date**: 2026-01-07

## Context and Problem Statement

The data ingestion system (`src/quivra/ingest/`) currently opens files, database connections, and other resources without explicit management. While Python's garbage collector eventually closes these resources, we need **guaranteed cleanup** for:

1. **Long-running processes**: Health server, watch mode
2. **Signal handling**: Graceful shutdown on SIGINT/SIGTERM
3. **Resource leaks**: File handles, DB connections, temp files
4. **Multi-file workflows**: Joining multiple sources

The `quivra.resources` module provides `ManagedResource` classes that integrate with the `CleanupRegistry`. Task 17.18.13 requires updating all data loaders to use these managed resources.

## Decision Drivers

* **Compatibility**: Don't break existing APIs
* **Minimal refactoring**: Loaders already return DataFrames; we don't want to change that
* **Opt-in**: Legacy code should still work
* **Performance**: No measurable overhead
* **Simplicity**: Should be easy to use correctly

## Current Architecture

### Loader Pattern

All loaders follow this pattern:

```python
def load_csv(path: str, **kwargs) -> pl.DataFrame:
    return pl.read_csv(path, **kwargs)
```

Polars handles file I/O internally. We don't explicitly open files.

### Problem Areas

1. **SQLite/DB loaders**: Open connections that may not close immediately
2. **Excel loaders**: Use `openpyxl` which opens file handles
3. **XML/YAML loaders**: May open temp files for processing
4. **Remote sources**: Download to temp files before processing

## Considered Options

### Option 1: Return `(DataFrame, ManagedResource)` Tuple

**Pros**: Explicit resource ownership  
**Cons**: Breaking API change, awkward to use

```python
df, resource = load_csv(path)
with resource:
    process(df)
```

### Option 2: Use Context Managers for Loaders

**Pros**: Pythonic, explicit cleanup  
**Cons**: Breaks existing API, verbose

```python
with load_csv_managed(path) as df:
    process(df)
```

### Option 3: Automatic Registration + Scope-Based Cleanup

**Pros**: No API changes, automatic cleanup  
**Cons**: Implicit, requires cleanup scopes

```python
with cleanup_registry.cleanup_scope():
    df = load_csv(path)  # Resources auto-registered
    process(df)
# Resources cleaned here
```

### Option 4: Hybrid - Managed Loaders for Specific Cases

**Pros**: Only wrap loaders that actually need management  
**Cons**: Inconsistent API

```python
# Most loaders: no change
df = load_csv(path)

# Database loaders: return ManagedDBConnection
conn = load_sqlite(path)
df = conn.query("SELECT * FROM table")
conn.close()
```

## Decision Outcome

Chosen option: **Option 3 (Automatic Registration + Scope-Based Cleanup)** for primary strategy, with **Option 4 (Hybrid)** for loaders that explicitly need connection management.

### Rationale

1. **No breaking changes**: Existing code continues to work
2. **Explicit cleanup scopes**: CLI and watch mode wrap execution in `cleanup_scope()`
3. **Selective management**: Only loaders with external resources (DB, temp files) register cleanup
4. **Simple for users**: Just wrap your code in a scope

## Implementation Plan

### Phase 1: Identify Loaders Needing Management

| Loader | Resource Type | Management Strategy |
|--------|--------------|---------------------|
| CSV | None (Polars handles it) | No change |
| JSON | None (Polars handles it) | No change |
| JSONL | None (Polars handles it) | No change |
| Parquet | None (Polars handles it) | No change |
| Arrow IPC | None (Polars handles it) | No change |
| TSV | None (Polars handles it) | No change |
| **SQLite** | DB Connection | **ManagedDBConnection** |
| **Excel** | File Handle | **Check if needed** |
| **XML** | Temp Files | **ManagedTempFile** |
| **YAML** | None (small files) | No change |
| **TOML** | None (small files) | No change |
| **Delta** | Directory Handle | **Check if needed** |
| **Iceberg** | Catalog Connection | **ManagedDBConnection** |
| **Remote HTTP/S3** | Temp Download | **ManagedTempFile** |

### Phase 2: Update SQLite Loader

**File**: `src/quivra/ingest/sqlite.py`

**Current**:
```python
def load_sqlite(path: str, table: str = None, query: str = None) -> pl.DataFrame:
    import connectorx as cx
    conn_str = f"sqlite://{path}"
    if query:
        return pl.read_database(query, conn_str)
    else:
        return pl.read_database(f"SELECT * FROM {table}", conn_str)
```

**Updated**:
```python
from quivra.resources import cleanup_registry, ManagedDBConnection

def load_sqlite(path: str, table: str = None, query: str = None) -> pl.DataFrame:
    import connectorx as cx
    
    conn_str = f"sqlite://{path}"
    
    # Note: connectorx doesn't expose a persistent connection object,
    # it's stateless. So we don't need to manage it.
    # But if we were using sqlite3:
    #
    # import sqlite3
    # conn = sqlite3.connect(path)
    # managed_conn = ManagedDBConnection(conn, name=f"sqlite-{path}")
    # ...use conn...
    # managed_conn will auto-close via cleanup_registry
    
    if query:
        return pl.read_database(query, conn_str)
    else:
        return pl.read_database(f"SELECT * FROM {table}", conn_str)
```

**Actually**: Since `connectorx` is stateless, SQLite doesn't need changes! ✅

### Phase 3: Update XML Loader

**File**: `src/quivra/ingest/xml.py`

XML loading may use temp files for XPath extraction. Check implementation:

```python
def load_xml(path: str, xpath: str = None) -> pl.DataFrame:
    from lxml import etree
    tree = etree.parse(path)  # Opens file handle
    # ...process...
```

**Update**: Use `ManagedTempFile` if we create temp files during processing.

### Phase 4: Update Remote Source Loaders

**File**: `src/quivra/ingest/loaders.py` or `src/quivra/ingest/utils.py`

Remote HTTP/S3 sources may download to temp files:

```python
def load_remote(url: str) -> pl.DataFrame:
    import tempfile
    with tempfile.NamedTemporaryFile(delete=False) as f:
        # Download to f
        temp_path = f.name
    
    # Load from temp_path
    df = pl.read_parquet(temp_path)
    os.remove(temp_path)  # Manual cleanup
    return df
```

**Update**:
```python
from quivra.resources import ManagedTempFile

def load_remote(url: str) -> pl.DataFrame:
    temp_file = ManagedTempFile(suffix='.parquet')
    # Download to temp_file.path
    download(url, temp_file.path)
    
    # Load DataFrame
    df = pl.read_parquet(temp_file.path)
    
    # temp_file will auto-delete via cleanup_registry
    return df
```

### Phase 5: Update CLI to Use Cleanup Scopes

**File**: `src/quivra/cli/main.py`

```python
from quivra.resources import cleanup_registry

def main():
    # ...parse args...
    
    with cleanup_registry.cleanup_scope():
        # All resources created here will be cleaned up
        final_config = load_configs_from_paths(args.config)
        df, exit_code, violations = run_pipeline(final_config)
        output_results(df, args.format)
    
    sys.exit(exit_code)
```

**Already done?** Check if this is already implemented.

### Phase 6: Testing

Create integration tests:

```python
def test_resource_cleanup_on_error():
    """Resources are cleaned even if pipeline fails."""
    with cleanup_registry.cleanup_scope():
        try:
            df = load_sqlite("test.db", table="nonexistent")
        except Exception:
            pass
    
    # Verify DB connection was closed
    # (Hard to test directly, but cleanup_registry should have logged it)
```

## Implementation Checklist

- [ ] Audit all loaders in `src/quivra/ingest/`
- [ ] Identify loaders with external resources
- [ ] Update loaders to use `ManagedResource` classes
- [ ] Wrap CLI execution in `cleanup_scope()`
- [ ] Wrap watch mode in `cleanup_scope()`
- [ ] Test resource cleanup on normal exit
- [ ] Test resource cleanup on error
- [ ] Test resource cleanup on signal (SIGINT/SIGTERM)
- [ ] Document managed resource pattern
- [ ] Update DEBUGGING.md with troubleshooting

## Files to Modify

1. `src/quivra/ingest/xml.py` - Use `ManagedTempFile` if needed
2. `src/quivra/ingest/utils.py` - Remote source temp files
3. `src/quivra/cli/main.py` - Wrap in `cleanup_scope()`
4. `src/quivra/cli/watch.py` - Wrap in `cleanup_scope()`
5. `tests/integration/test_cleanup.py` - Add loader cleanup tests

## Success Criteria

1. **No resource leaks**: All file handles closed, DB connections disposed
2. **Signal handling**: Resources cleaned on SIGINT/SIGTERM
3. **No API breaks**: Existing loader calls work unchanged
4. **Performance**: No measurable overhead (<1% slowdown)
5. **Documentation**: Clear examples in DEBUGGING.md

## Risks and Mitigation

### Risk 1: Polars Internal Handles

**Risk**: Polars may open file handles internally that we can't manage.  
**Mitigation**: Polars uses Rust with RAII; handles are auto-closed. We only manage *our* resources.

### Risk 2: Cleanup Scope Forgotten

**Risk**: Developer forgets to wrap code in `cleanup_scope()`.  
**Mitigation**: Document pattern, add linter rule, global `atexit` fallback.

### Risk 3: Performance Overhead

**Risk**: Cleanup registry adds latency.  
**Mitigation**: Benchmark before/after. Registry uses dict lookup (O(1)).

## Related Tasks

- 17.18.1-17.18.12: Completed (CleanupRegistry, ManagedResource classes)
- 17.18.14: Cleanup logging (completed)
- 17.18.15-17.18.17: Tests and docs (completed)

## References

- `src/quivra/resources.py` - Cleanup infrastructure
- `docs/DEBUGGING.md` - Resource cleanup patterns
- Python `atexit` module
- Rust RAII pattern (Polars internals)
