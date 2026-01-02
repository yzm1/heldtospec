# Planning Document: Ingest Module Test Coverage

**Task ID**: 6.2.3  
**Objective**: Increase `src/quivra/ingest/__init__.py` test coverage from 66% to 90%  
**Current State**: 273 lines total, 94 lines missing coverage  
**Target**: 90% coverage (~246 lines covered, allow ~27 lines missing)  
**Complexity**: Medium  
**Priority**: Must

---

## Current Coverage Analysis

### Module Breakdown
- `ingest/__init__.py`: **66%** (273 lines, 94 missing) ⚠️ Main target
- `ingest/loaders.py`: **94%** (33 lines, 2 missing) ✅ Already good

### Missing Coverage Lines in __init__.py
```
Lines 35-70, 84, 91, 95, 105, 108, 127-131, 137-140, 142-145, 170-171, 188-191, 
214-225, 229-236, 242, 246-247, 294-300, 302, 312, 327-331, 334, 346, 349, 355-356, 
360-363, 377, 384, 409, 445, 448-451, 485-494, 502, 510, 519, 528-533
```

---

## Gap Analysis by Function

### 1. `_suggest_similar_files` (lines 22-72)
**Missing**: Lines 35-70
- **Uncovered scenarios**:
  - Parent directory doesn't exist (line 35)
  - Deep directory search (depth loop lines 44-47)
  - Reaching filesystem root (lines 45-47)
  - Non-existent search directory (lines 49-50)
  - File globbing with extension matching (lines 53-58)
  - get_close_matches logic (line 61)
  - Breaking out when matches found (line 64)
  - PermissionError/OSError handling (lines 67-68)

### 2. `_validate_column_names` (lines 75-111)
**Missing**: Lines 84, 91, 95, 105, 108
- **Uncovered scenarios**:
  - Empty columns list (line 84 - early return)
  - Detecting duplicate columns (lines 91-95)
  - Raising DataIngestError for duplicates (line 95)
  - Detecting problematic characters (\n, \r, \t, \0, whitespace) (lines 105-108)
  - Warning log for problematic columns (line 108)

### 3. `_read_json_base` (lines 114-149)
**Missing**: Lines 127-131, 137-140, 142-145
- **Uncovered scenarios**:
  - List of primitives (non-dict/list) handling (lines 127-131)
  - Single dict wrapping (lines 137-138)
  - Empty list warning and return (lines 142-145)

### 4. `_apply_data_path` (lines 170-246)
**Missing**: Lines 170-171, 188-191, 214-225, 229-236, 242, 246-247
- **Uncovered scenarios**:
  - Empty DataFrame early exit (lines 170-171)
  - Missing column warning and original frame return (lines 188-191)
  - List of Structs handling (lines 214-225)
  - Empty struct handling (lines 220-225, 236)
  - Error handling and warning logs (lines 242, 246-247)

### 5. `_safe_json_loads` (lines 249-258)
**Missing**: None
- ✅ Already covered

### 6. `_is_remote_path` and `_get_extension` (lines 261-270)
**Missing**: None
- ✅ Already covered

### 7. `_read_database` (lines 273-283)
**Missing**: Lines 294-300, 302
- **Uncovered scenarios**:
  - Database connection and query execution (likely requires mock)
  - Database read failure exception handling

### 8. `load_source` main function (lines 286-538)
**Missing**: Lines 312, 327-331, 334, 346, 349, 355-356, 360-363, 377, 384, 409, 
445, 448-451, 485-494, 502, 510, 519, 528-533
- **Uncovered scenarios**:
  - **Database sources**: Lines 294-300, 302
  - **Remote path handling**: Lines 312, 327-331
  - **File not found error with suggestions**: Lines 334, 346, 349
  - **Non-file path error**: Lines 355-356
  - **Remote JSON not supported error**: Lines 360-363
  - **Unsupported file type error**: Line 377
  - **Column selection edge cases**: Lines 409, 445, 448-451
  - **JSON normalization**: Lines 485-494, 502, 510, 519
  - **Row filtering**: Lines 528-533

---

## Testing Strategy

### Phase 1: Low-Hanging Fruit (Quick Wins)
**Target**: +15% coverage in 20 minutes
- Test `_validate_column_names` with duplicates and problematic characters
- Test `_read_json_base` with primitives list, single dict, empty list
- Test error paths: file not found, unsupported file type
- Test column selection edge cases (None, empty list, missing columns)

### Phase 2: Core Path Scenarios
**Target**: +10% coverage in 30 minutes
- Test `_apply_data_path` with nested structs and lists
- Test empty DataFrame handling
- Test column renaming edge cases
- Test file path validation and suggestions

### Phase 3: Advanced Features
**Target**: +5% coverage in 30 minutes
- Test JSON normalization (complex feature)
- Test remote path detection
- Test row filtering with SQL expressions
- Mock database source loading

### Phase 4: Edge Cases & Cleanup
**Target**: Reach 90%+ in 20 minutes
- Test `_suggest_similar_files` with various directory structures
- Test PermissionError handling
- Test cache clearing functionality
- Verify all warning and error logs are triggered

---

## Implementation Plan

### Step 1: Review Existing Tests
- Check `tests/unit/test_ingest_helpers.py` (currently skipped)
- Check `tests/integration/test_ingest_dag.py` for coverage overlap
- Identify what's already tested indirectly

### Step 2: Create Comprehensive Test File
- Create or enhance `tests/unit/test_ingest_unit.py`
- Use pytest fixtures for common test data
- Mock file system operations where appropriate
- Use `tmp_path` fixture for file operations

### Step 3: Write Tests Systematically
Priority order:
1. **Input validation tests** (columns, paths)
2. **JSON handling tests** (primitives, empty, single dict)
3. **File loading error tests** (not found, unsupported)
4. **Column selection/rename tests**
5. **data_path navigation tests** (structs, lists, empty)
6. **JSON normalization tests** (most complex)
7. **Database source tests** (mock required)
8. **Remote path tests**

### Step 4: Verify Coverage
- Run: `pytest tests/unit/test_ingest_unit.py --cov=src/quivra/ingest --cov-report=term-missing`
- Identify remaining gaps
- Add targeted tests for any remaining uncovered lines

---

## Success Criteria

- ✅ `ingest/__init__.py` coverage ≥ 90%
- ✅ All tests pass (no regressions)
- ✅ Tests are maintainable and well-documented
- ✅ Mock usage is appropriate (not over-mocked)
- ✅ Edge cases are covered (empty data, missing files, malformed JSON)

---

## Risk Mitigation

1. **Complex JSON normalization**: Break into smaller test cases, test each step
2. **File system mocking**: Use `tmp_path` fixture, avoid brittle mocks
3. **Database testing**: Mock `pl.read_database_uri`, test error handling
4. **Remote paths**: Test detection logic, mock actual remote loading
5. **Overly defensive code**: Some lines may be unreachable - document and accept if <90%

---

## Estimated Time

- **Planning & Analysis**: 10 minutes ✅
- **Implementation**: 60-80 minutes
  - Phase 1: 20 minutes
  - Phase 2: 30 minutes
  - Phase 3: 30 minutes
  - Phase 4: 20 minutes
- **Testing & Validation**: 10 minutes
- **Total**: ~90 minutes

---

## Notes

- Current tests at `tests/unit/test_ingest_helpers.py` are skipped with note: "covered by integration"
- May need to un-skip or create new test file
- JSON normalization is complex - may require multiple test cases
- Database source testing requires careful mocking
- Remote path testing should focus on detection, not actual remote loading
