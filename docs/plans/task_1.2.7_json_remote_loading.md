# Task 1.2.7: JSON Remote Loading with Eager Path Handling

**Status**: In Progress  
**Owner**: A1  
**Priority**: Should  
**Complexity**: Medium  
**Dependencies**: 1.2.3 (completed)

---

## Overview

Currently, remote JSON loading is not supported - attempting to load JSON from S3/HTTP raises a `ConfigError`. This task implements remote JSON loading using fsspec or direct HTTP fetching with eager DataFrame construction.

## Current State

From `src/quivra/ingest.py` lines 318-322:
```python
if file_suffix == ".json":
    if is_remote:
        raise ConfigError(
            f"Remote JSON loading is not supported for: {fs.path}. "
            "Use a local JSON file or convert to CSV/Parquet for remote sources."
        )
```

Local JSON loading works via `_read_json_base()` which:
1. Reads file with `pathlib.Path.read_text()`
2. Parses with `json.loads()`
3. Converts to Polars DataFrame

## Problem Analysis

**Challenge**: Remote paths (s3://, http://) cannot use `pathlib.Path.read_text()`.

**Options**:
1. Use `fsspec` to fetch remote JSON content (works with s3://, http://, gs://, etc.)
2. Use `requests` library for HTTP/HTTPS only
3. Let Polars handle it (but Polars' `read_json()` may not support all our use cases)

**Recommended**: Use `fsspec` for consistency with Polars' remote file handling.

## Proposed Solution

### 1. Create `_read_json_remote()` function
- Accept `path_str: str` parameter
- Use fsspec to open and read remote file
- Parse JSON content
- Apply same logic as `_read_json_base()` for primitives/dicts/lists
- Return eager `pl.DataFrame`

### 2. Update `load_file()` function
- Remove the remote JSON error check
- For remote JSON paths, call `_read_json_remote()` instead of `_read_json_base()`
- Apply `_apply_data_path()` if needed
- Convert to LazyFrame

### 3. Caching strategy
- Remote JSON should use same `@lru_cache` pattern as local JSON
- Cache key is the full URL/path string
- Cache size controlled by `CACHE_SIZE` constant

## Implementation Steps

1. **Add fsspec dependency check**
   - fsspec should already be available (Polars uses it)
   - Add error handling if fsspec unavailable

2. **Create `_read_json_remote()` function**
   ```python
   @lru_cache(maxsize=CACHE_SIZE)
   def _read_json_remote(path_str: str) -> pl.DataFrame:
       """Reads JSON from remote path using fsspec."""
       import fsspec
       
       logger.debug(f"Reading remote JSON: {path_str}")
       try:
           with fsspec.open(path_str, "r", encoding="utf-8") as f:
               raw_text = f.read()
           data = json.loads(raw_text)
           
           # Same logic as _read_json_base
           if isinstance(data, list) and data and not isinstance(data[0], (dict, list)):
               return pl.DataFrame({"value": data})
           if isinstance(data, dict):
               data = [data]
           if not data:
               logger.warning(f"JSON file {path_str} loaded as empty list.")
               return pl.DataFrame()
           return pl.DataFrame(data)
       except Exception as e:
           raise DataIngestError(f"Failed to load remote JSON from {path_str}: {e}") from e
   ```

3. **Update `load_file()` JSON branch**
   ```python
   if file_suffix == ".json":
       if is_remote:
           df_eager = _read_json_remote(fs.path)
       else:
           df_eager = _read_json_base(str(file_path))
       
       if fs.data_path:
           df_eager = _apply_data_path(df_eager, fs.data_path)
       lf = df_eager.lazy()
   ```

4. **Error handling**
   - Network errors (timeouts, connection failures)
   - Authentication errors (S3 credentials)
   - JSON parsing errors
   - Empty/invalid responses

## Testing Strategy

1. **Unit tests** (tests/unit/test_ingest_helpers.py)
   - Test `_read_json_remote()` with mocked fsspec
   - Test primitive list handling
   - Test dict handling
   - Test empty JSON

2. **Integration tests** (covered by task 1.2.9 and future tasks)
   - Test HTTP JSON loading (task 1.2.9 covers CSV, need JSON variant)
   - Test S3 JSON loading (task 1.2.6)

## Success Criteria

- [ ] Remote JSON files load successfully from http://, https://, s3:// paths
- [ ] Same data transformations work (primitives → value column, dict wrapping, etc.)
- [ ] `data_path` extraction works on remote JSON
- [ ] Errors provide helpful messages (auth, network, parsing)
- [ ] Caching works correctly (same URL reuses cached DataFrame)
- [ ] All existing tests pass
- [ ] New unit tests cover edge cases

## Risk Assessment

**Low Risk**:
- Incremental change, doesn't modify existing local JSON logic
- fsspec already used by Polars, so dependency exists
- Can fall back to local-only if issues arise

**Potential Issues**:
- Large remote JSON files may cause memory issues (eager loading)
- S3 authentication setup complexity (document in error messages)
- Different fsspec backends may behave differently

## Future Enhancements (Out of Scope)

- Streaming JSON parsing for very large files
- Automatic retry logic for transient network errors
- Progress indication for large downloads
- Compression support (gzip, bzip2)
