# Task 1.2.6: Integration Test - Load S3 CSV with Mocked s3fs

**Status**: In Progress  
**Owner**: A1  
**Priority**: Should  
**Complexity**: Medium  
**Dependencies**: 1.2.3 (completed), 1.2.9 (completed)

---

## Overview

Create integration tests for loading CSV files from S3 paths (`s3://bucket/path/file.csv`) using mocked s3fs operations. This builds on task 1.2.9 which created the test infrastructure for remote sources.

## Current State

From task 1.2.9:
- `tests/integration/test_remote_sources.py` exists with HTTP/HTTPS tests
- Mocking infrastructure using `pytest-mock`
- Test patterns established for remote CSV loading

From task 1.2.3:
- `_is_remote_path()` detects `s3://` paths
- Polars `scan_csv()` handles S3 URLs natively (via fsspec)
- Remote path detection working

## Problem Analysis

**What needs testing:**
1. S3 CSV file loading with valid credentials
2. S3 authentication failures (403, 401)
3. S3 bucket not found (404)
4. S3 connection/network issues
5. S3 with different regions
6. S3-specific error messages and hints

**Mocking strategy:**
- Mock `polars.scan_csv()` for success cases (Polars handles S3 internally)
- Mock to raise exceptions for error cases
- Verify error messages contain S3-specific guidance

## Implementation Plan

### 1. Add S3 Test Class

Add to `tests/integration/test_remote_sources.py`:
```python
class TestS3Loading:
    """Tests for loading files from S3."""
```

### 2. S3 CSV Success Test
```python
def test_s3_csv_basic(self, mocker):
    """Test loading CSV from S3 path."""
    csv_data = pl.DataFrame({"id": [1, 2], "value": ["a", "b"]})
    mock_lazy = csv_data.lazy()
    
    mock_scan_csv = mocker.patch("polars.scan_csv", return_value=mock_lazy)
    
    fs = FileSource(alias="s3_data", path="s3://my-bucket/data/file.csv")
    result = load_file(fs)
    
    # Verify S3 path passed to scan_csv
    mock_scan_csv.assert_called_once()
    assert "s3://my-bucket/data/file.csv" in str(mock_scan_csv.call_args)
    
    df = result.collect()
    assert df.shape == (2, 2)
```

### 3. S3 Authentication Error Test
```python
def test_s3_csv_auth_error(self, mocker):
    """Test S3 loading with authentication failure."""
    # Mock scan_csv to raise an exception indicating auth failure
    mock_scan_csv = mocker.patch(
        "polars.scan_csv",
        side_effect=Exception("403 Forbidden: Access Denied")
    )
    
    fs = FileSource(alias="private", path="s3://private-bucket/secret.csv")
    
    with pytest.raises(Exception) as exc_info:
        load_file(fs).collect()
    
    error_msg = str(exc_info.value)
    assert "403" in error_msg or "forbidden" in error_msg.lower()
```

### 4. S3 Bucket Not Found Test
```python
def test_s3_csv_bucket_not_found(self, mocker):
    """Test S3 loading with non-existent bucket."""
    mock_scan_csv = mocker.patch(
        "polars.scan_csv",
        side_effect=Exception("404 Not Found: The specified bucket does not exist")
    )
    
    fs = FileSource(alias="missing", path="s3://nonexistent-bucket/data.csv")
    
    with pytest.raises(Exception) as exc_info:
        load_file(fs).collect()
    
    assert "404" in str(exc_info.value) or "not found" in str(exc_info.value).lower()
```

### 5. S3 Path Detection Test
```python
def test_s3_path_detected(self, mocker):
    """Test that S3 paths are correctly identified as remote."""
    csv_data = pl.DataFrame({"a": [1]}).lazy()
    mocker.patch("polars.scan_csv", return_value=csv_data)
    
    fs = FileSource(alias="s3_test", path="s3://bucket/file.csv")
    result = load_file(fs)
    
    # Should not raise FileNotFoundError (no local file existence check)
    assert isinstance(result, pl.LazyFrame)
```

### 6. S3 with Data Transformations
```python
def test_s3_csv_with_select(self, mocker):
    """Test S3 CSV loading with column selection."""
    csv_data = pl.DataFrame({
        "col_a": [1, 2],
        "col_b": [3, 4],
        "col_c": [5, 6]
    }).lazy()
    
    mocker.patch("polars.scan_csv", return_value=csv_data)
    
    fs = FileSource(
        alias="s3_select",
        path="s3://bucket/data.csv",
        select=["col_a", "col_c"]
    )
    result = load_file(fs)
    df = result.collect()
    
    assert df.columns == ["col_a", "col_c"]
```

## Success Criteria

- [ ] 5-6 tests added to TestS3Loading class
- [ ] S3 path detection works (no local file check)
- [ ] Basic S3 CSV loading test passes
- [ ] Authentication error test verifies helpful error messages
- [ ] Bucket not found test passes
- [ ] Data transformations work with S3 sources
- [ ] All existing tests still pass

## Testing Strategy

1. **Unit level**: Mock `polars.scan_csv()` calls
2. **Integration level**: Verify error propagation and messages
3. **No real S3 calls**: All tests use mocks (fast, no credentials needed)

## Notes

- S3 credential setup (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY) is already documented in error messages from task 1.2.7
- Polars handles S3 via fsspec/s3fs internally
- Tests verify integration points, not S3/fsspec internals
- Real S3 tests could be added later with `@pytest.mark.slow` and optional credentials

## Risk Assessment

**Low Risk**:
- Building on existing test infrastructure
- Mocking strategy proven in task 1.2.9
- No external dependencies (no real S3 calls)

**Considerations**:
- Polars' internal S3 error messages may vary by version
- Test assertions should be flexible for different error formats
