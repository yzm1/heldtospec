# Task 1.4.4: Schema Caching Implementation

**Status**: in-progress
**Owner**: A1
**Complexity**: Medium
**Priority**: Could
**Dependencies**: 0.3.2 (completed)

## Objective

Implement schema caching to avoid re-inferring file schemas on every run, improving performance for:
- Large files that take time to read for schema inference
- Repeated runs of the same configuration
- Validation commands that need schema information

## Current State

Looking at the ingest module:
- `load_source()` calls `lf.collect_schema()` to get column information
- Schema is inferred every time a file is loaded
- No persistence or caching mechanism exists
- This is called multiple times:
  1. Initial load for column validation
  2. After column selection for rename validation
  3. At the end for final validation

## Implementation Plan

### 1. Schema Cache Storage

**Location**: Use a simple file-based cache in `.quivra/schema_cache/`
- Key: Hash of (file_path + modification_time + file_size)
- Value: Schema as JSON (column names + types)
- Invalidation: Check file mtime and size

**Alternative**: In-memory cache only (simpler, no persistence)
- Use `functools.lru_cache` or simple dict
- Cache cleared between runs
- Still useful for multiple calls within same run

### 2. Cache Key Generation

```python
def _get_schema_cache_key(path: str | Path) -> str:
    """Generate cache key for file schema based on path and modification time."""
    path_obj = Path(path)
    if not path_obj.exists():
        return None
    
    stat = path_obj.stat()
    # Combine path, mtime, and size to detect changes
    key_parts = (str(path_obj.absolute()), stat.st_mtime, stat.st_size)
    return hashlib.md5(str(key_parts).encode()).hexdigest()
```

### 3. Schema Cache Functions

```python
# In-memory cache (session-level)
_SCHEMA_CACHE: dict[str, Schema] = {}

def _get_cached_schema(path: str | Path) -> Schema | None:
    """Retrieve cached schema if available and valid."""
    key = _get_schema_cache_key(path)
    if key is None:
        return None
    return _SCHEMA_CACHE.get(key)

def _cache_schema(path: str | Path, schema: Schema) -> None:
    """Cache schema for given file path."""
    key = _get_schema_cache_key(path)
    if key:
        _SCHEMA_CACHE[key] = schema
```

### 4. Integration in load_source()

Modify `load_source()` to check cache before calling `collect_schema()`:

```python
# Before: original_schema = lf.collect_schema()
cached_schema = _get_cached_schema(fs.path)
if cached_schema is not None:
    logger.debug(f"Using cached schema for '{fs.path}'")
    original_schema = cached_schema
else:
    original_schema = lf.collect_schema()
    _cache_schema(fs.path, original_schema)
    logger.debug(f"Cached schema for '{fs.path}'")
```

### 5. Testing Strategy

Create `tests/unit/test_schema_cache.py`:
- Test cache hit for same file
- Test cache miss for modified file (update mtime)
- Test cache miss for deleted file
- Test cache correctly invalidates on content change
- Test multiple files don't collide
- Test performance improvement (measure time saved)

## Implementation Steps

1. **Add cache functions** (10 min)
   - Add `_SCHEMA_CACHE` dict
   - Implement `_get_schema_cache_key()`
   - Implement `_get_cached_schema()`
   - Implement `_cache_schema()`

2. **Integrate into load_source()** (5 min)
   - Replace `lf.collect_schema()` calls with cache check
   - Add debug logging for cache hits/misses

3. **Write tests** (20 min)
   - Test cache hits
   - Test cache invalidation
   - Test edge cases (non-existent files, modified files)

4. **Documentation** (5 min)
   - Update docstring for `load_source()` to mention caching
   - Add comment explaining cache strategy

## Success Criteria

- ✅ Schema caching reduces redundant `collect_schema()` calls
- ✅ Cache correctly invalidates when files are modified
- ✅ Tests verify cache behavior
- ✅ No impact on existing functionality (backward compatible)
- ✅ Performance improvement measurable in tests

## Notes

- **Scope**: In-memory caching only (no file persistence)
  - Simpler implementation
  - Still provides value for single run with multiple schema checks
  - Can be extended to file-based cache later if needed

- **Remote files**: Skip caching for remote paths (http://, s3://, etc.)
  - Modification time not reliable
  - Network latency already dominates

- **Trade-offs**:
  - Pro: Faster repeated schema checks within same run
  - Con: Memory usage grows with number of unique files (not an issue in practice)

## Estimated Time

Total: ~40 minutes
- Implementation: 15 min
- Testing: 20 min
- Documentation: 5 min
