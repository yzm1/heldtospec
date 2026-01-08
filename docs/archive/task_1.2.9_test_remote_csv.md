# Task 1.2.9: Test Remote CSV Loading (HTTP with Mocked Requests)

**Status**: In Progress  
**Owner**: A1  
**Priority**: Should  
**Complexity**: Medium  
**Dependencies**: 1.2.3 (completed)

---

## Overview

Remote file loading is implemented (task 1.2.3) but lacks integration tests to verify it works correctly. This task creates comprehensive tests for HTTP/HTTPS CSV loading using mocked network requests.

## Current State

From `src/quivra/ingest.py`:
- `_is_remote_path()` detects s3://, http://, https://, gs://, abfs://
- `load_file()` delegates to Polars for remote CSV/Parquet loading
- No tests currently exist for remote sources

## Testing Strategy

### Test Framework
- Use `pytest` with fixtures
- Mock network requests with `pytest-mock` or `responses` library
- Create test CSV data in memory

### Test Scenarios

1. **Basic HTTP CSV loading**
   - Mock HTTP GET for CSV file
   - Verify correct DataFrame returned
   - Verify columns, rows, data types

2. **HTTPS CSV loading**
   - Same as HTTP but with https:// URL
   - Verify SSL handling works

3. **CSV with query parameters**
   - URL like `http://example.com/data.csv?token=abc123`
   - Verify extension detection works (`.csv` extracted correctly)

4. **Network error handling**
   - Mock connection timeout
   - Mock 404 Not Found
   - Mock 500 Server Error
   - Verify helpful error messages

5. **Authentication scenarios**
   - Mock 401 Unauthorized
   - Mock 403 Forbidden
   - Verify error messages suggest auth setup

6. **Large CSV streaming**
   - Mock large CSV response
   - Verify Polars handles it lazily
   - Verify memory doesn't explode

7. **CSV with data transformations**
   - Select columns
   - Rename columns
   - Filter rows
   - Verify all work with remote sources

## Implementation Plan

### File Structure
Create `tests/integration/test_remote_sources.py`:
```python
import pytest
import polars as pl
from unittest.mock import patch, MagicMock
from src.quivra.ingest import load_file
from src.quivra.config import FileSource
from src.quivra.errors import DataIngestError, RemoteSourceError

# Could also use 'responses' library for cleaner HTTP mocking
import responses
```

### Test 1: Basic HTTP CSV
```python
@responses.activate
def test_load_http_csv_basic():
    """Test loading a CSV file from HTTP URL."""
    csv_data = "col1,col2,col3\n1,a,x\n2,b,y\n3,c,z\n"
    responses.add(
        responses.GET,
        "http://example.com/data.csv",
        body=csv_data,
        status=200,
        content_type="text/csv"
    )
    
    fs = FileSource(alias="test", path="http://example.com/data.csv")
    lf = load_file(fs)
    df = lf.collect()
    
    assert df.shape == (3, 3)
    assert df.columns == ["col1", "col2", "col3"]
    assert df["col1"].to_list() == [1, 2, 3]
```

### Test 2: HTTPS with query params
```python
@responses.activate
def test_load_https_csv_with_query_params():
    """Test loading CSV from HTTPS URL with query parameters."""
    csv_data = "name,value\nalice,100\nbob,200\n"
    responses.add(
        responses.GET,
        "https://api.example.com/data.csv?token=secret&format=csv",
        body=csv_data,
        status=200
    )
    
    fs = FileSource(
        alias="api_data",
        path="https://api.example.com/data.csv?token=secret&format=csv"
    )
    lf = load_file(fs)
    df = lf.collect()
    
    assert df.shape == (2, 2)
    assert df["name"].to_list() == ["alice", "bob"]
```

### Test 3: Network errors
```python
@responses.activate
def test_load_http_csv_connection_error():
    """Test helpful error message on connection failure."""
    responses.add(
        responses.GET,
        "http://unreachable.example.com/data.csv",
        body=Exception("Connection refused")
    )
    
    fs = FileSource(alias="broken", path="http://unreachable.example.com/data.csv")
    
    with pytest.raises((DataIngestError, RemoteSourceError)) as exc_info:
        load_file(fs).collect()
    
    # Verify error message is helpful
    assert "Connection" in str(exc_info.value) or "network" in str(exc_info.value).lower()
```

### Test 4: HTTP 404
```python
@responses.activate
def test_load_http_csv_not_found():
    """Test 404 error handling."""
    responses.add(
        responses.GET,
        "http://example.com/missing.csv",
        status=404,
        body="Not Found"
    )
    
    fs = FileSource(alias="missing", path="http://example.com/missing.csv")
    
    with pytest.raises((DataIngestError, RemoteSourceError, FileNotFoundError)) as exc_info:
        load_file(fs).collect()
    
    assert "404" in str(exc_info.value) or "not found" in str(exc_info.value).lower()
```

### Test 5: With data transformations
```python
@responses.activate
def test_load_http_csv_with_select():
    """Test remote CSV with column selection."""
    csv_data = "a,b,c,d\n1,2,3,4\n5,6,7,8\n"
    responses.add(
        responses.GET,
        "http://example.com/data.csv",
        body=csv_data,
        status=200
    )
    
    fs = FileSource(
        alias="selected",
        path="http://example.com/data.csv",
        select=["a", "c"]
    )
    lf = load_file(fs)
    df = lf.collect()
    
    assert df.columns == ["a", "c"]
    assert df.shape == (2, 2)
```

## Mocking Approach

### Option 1: `responses` library (Recommended)
- Clean API for mocking HTTP requests
- Declarative: `@responses.activate` decorator
- Widely used in Python testing

### Option 2: `pytest-mock` with fsspec
- Mock fsspec.open() calls
- More low-level, harder to maintain

### Option 3: `unittest.mock` with Polars internals
- Mock Polars' internal HTTP handling
- Too fragile, couples to Polars implementation

**Decision**: Use `responses` library for cleaner, more maintainable tests.

## Dependencies

Check if `responses` is in dev dependencies:
```bash
grep responses pyproject.toml
```

If not, add to `[project.optional-dependencies]` under `dev`:
```toml
dev = [
    # ... existing deps ...
    "responses>=0.24.0",
]
```

## Success Criteria

- [ ] 6-8 tests cover HTTP/HTTPS CSV loading scenarios
- [ ] Network errors produce helpful messages
- [ ] Query parameters in URLs handled correctly
- [ ] Data transformations (select, rename, filter) work on remote CSVs
- [ ] All tests pass in CI
- [ ] Test file documents how to run tests locally
- [ ] Existing integration tests still pass

## Integration with Task 1.2.7

Task 1.2.7 implements remote JSON loading. This task (1.2.9) focuses on CSV but the test infrastructure can be reused:
- Same test file (`test_remote_sources.py`)
- Same mocking approach (`responses` library)
- Add JSON-specific tests after 1.2.7 completes

## Future Enhancements

- Task 1.2.6: S3 CSV tests with mocked s3fs
- Task 1.2.10: GCS and Azure blob tests
- Task 1.3.x: Database connection tests

## Notes

- Polars handles HTTP CSV natively, so we're mostly testing integration
- Real network tests could be added as optional (with `@pytest.mark.slow`)
- Consider adding tests to verify caching behavior
