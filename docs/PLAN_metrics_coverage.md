# Planning Document: Metrics Modules Test Coverage

**Task ID**: 6.2.9  
**Objective**: Increase metrics modules test coverage from 78% to 90%  
**Current State**: 681 lines total, 153 lines missing coverage  
**Target**: 90% coverage (~613 lines covered, allow ~68 lines missing)  
**Complexity**: High  
**Priority**: Must

---

## Current Coverage Analysis

### Module Breakdown (Sorted by Priority)

| Module | Lines | Missing | Coverage | Priority |
|--------|-------|---------|----------|----------|
| **pearson_r.py** | 34 | 26 | **24%** ⚠️⚠️ | CRITICAL |
| **stability_checks.py** | 155 | 58 | **63%** ⚠️ | HIGH |
| **completeness.py** | 30 | 7 | **77%** | MEDIUM |
| **basic_stats.py** | 165 | 26 | **84%** | MEDIUM |
| **consistency_checks.py** | 26 | 4 | **85%** | LOW |
| **ml/reasoning_checks.py** | 53 | 8 | **85%** | LOW |
| **network/source_validation.py** | 70 | 9 | **87%** | LOW |
| **validity_checks.py** | 145 | 15 | **90%** ✅ | DONE |
| **Other modules** | 3 | 0 | **100%** ✅ | DONE |

**Total**: 681 lines, 153 missing (78% coverage)  
**Gap to target**: +12% needed (+82 lines to cover, but we need to reduce missing from 153 to 68 = -85 lines)

---

## Gap Analysis by Module

### 1. pearson_r.py (24% coverage) - CRITICAL
**Missing**: Lines 19-52 (almost entire file)
- **Impact**: 26 missing lines
- **Complexity**: Low (single correlation function)
- **Quick win**: Adding 1-2 tests could cover most of this module
- **What's needed**:
  - Test basic correlation calculation
  - Test error handling (non-numeric columns)
  - Test edge cases (empty data, constant values)

### 2. stability_checks.py (63% coverage) - HIGH PRIORITY
**Missing**: Lines 30, 42-45, 62-66, 97, 114-150, 161-197, 209-214, 236-237, 248, 259, 274-275, 285, 328-329, 331-333, 348, 350-355
- **Impact**: 58 missing lines (largest gap)
- **Complexity**: High (multiple complex functions)
- **Functions to cover**:
  - cross_run_stability (lines 114-150, 161-197): Comparing metrics across runs
  - value_anomaly_zscore (lines 209-214, 236-237, etc.): Z-score anomaly detection
  - Edge cases: insufficient data, missing columns, non-numeric data
- **Already tested**: Some tests exist but don't cover all branches

### 3. completeness.py (77% coverage) - MEDIUM
**Missing**: Lines 34-36, 57, 65-67
- **Impact**: 7 missing lines
- **Quick win**: Should be easy to cover
- **What's needed**:
  - Test warning logs for non-numeric columns
  - Test error paths in null_percentage and empty_rows

### 4. basic_stats.py (84% coverage) - MEDIUM
**Missing**: Lines 55, 57-59, 89-91, 120-122, 149-153, 180-182, 209-211, 238-240, 273, 293-298
- **Impact**: 26 missing lines
- **Pattern**: Warning logs for non-numeric columns across multiple functions
- **What's needed**:
  - Test non-numeric column warnings for: min, max, mean, median, std_dev, count_distinct, mode
  - Test empty DataFrame cases

### 5. Other modules (already good coverage)
- consistency_checks.py (85%): 4 missing lines - edge cases
- ml/reasoning_checks.py (85%): 8 missing lines - error paths
- network/source_validation.py (87%): 9 missing lines - edge cases
- validity_checks.py (90%): 15 missing lines - already at target ✅

---

## Testing Strategy

### Phase 1: Critical Coverage (pearson_r.py) - 20 minutes
**Target**: +26 lines covered → 50% of gap closed
- Test pearson correlation with valid numeric data
- Test error handling for non-numeric columns
- Test edge cases (constant values, NaN, empty data)

### Phase 2: High Impact (stability_checks.py) - 40 minutes
**Target**: +30-40 lines covered → close remaining gap
- Test cross_run_stability with matching/different metrics
- Test value_anomaly_zscore with various scenarios
- Test insufficient data warnings
- Test edge cases for both functions

### Phase 3: Quick Wins (completeness.py, consistency_checks.py) - 15 minutes
**Target**: +10 lines covered
- Test non-numeric column warnings
- Test empty data edge cases
- Complete coverage for small modules

### Phase 4: Polish (basic_stats.py) - 20 minutes
**Target**: +10-15 lines covered
- Test non-numeric warnings for each basic stats function
- Reach 90% coverage for basic_stats

### Phase 5: Final Validation - 5 minutes
- Run full coverage check
- Verify 90%+ achieved
- Document any remaining gaps

---

## Implementation Plan

### Step 1: Analyze Existing Tests
- Review tests/unit/metrics/test_metrics_*.py
- Identify what's already covered
- Find patterns in missing coverage

### Step 2: Add Tests for pearson_r.py
Priority: CRITICAL (24% → target 90%+)
- Create test file if doesn't exist
- Add 5-6 tests covering all scenarios
- Should be straightforward correlation tests

### Step 3: Enhance stability_checks.py Tests
Priority: HIGH (63% → target 85%+)
- Review existing tests in test_metrics_stability.py
- Add tests for uncovered branches
- Focus on cross_run_stability and value_anomaly_zscore edge cases

### Step 4: Complete Small Modules
Priority: MEDIUM
- completeness.py: Add 2-3 tests for warnings
- consistency_checks.py: Add 1-2 edge case tests
- basic_stats.py: Add warning tests for each function

### Step 5: Verify and Document
- Run: `pytest tests/unit/metrics/ --cov=src/metrics --cov-report=term-missing`
- Verify ≥90% coverage
- Document any intentional exclusions

---

## Success Criteria

- ✅ Overall metrics module coverage ≥ 90%
- ✅ pearson_r.py coverage ≥ 85%
- ✅ stability_checks.py coverage ≥ 80%
- ✅ All other modules ≥ 85%
- ✅ All tests pass (no regressions)
- ✅ Tests are maintainable and well-documented

---

## Risk Mitigation

1. **Complex stability functions**: Break into smaller test cases, test each scenario separately
2. **Statistical functions**: Use known examples with expected outputs
3. **Time-series data**: Mock run comparisons with controlled data
4. **Edge cases**: Test empty data, NaN, Inf, non-numeric separately
5. **Some code may be defensive**: Accept 90% as sufficient if remaining 10% is unreachable

---

## Estimated Time

- **Planning & Analysis**: 10 minutes ✅
- **Implementation**:
  - Phase 1 (pearson_r): 20 minutes
  - Phase 2 (stability_checks): 40 minutes
  - Phase 3 (quick wins): 15 minutes
  - Phase 4 (basic_stats): 20 minutes
  - Phase 5 (validation): 5 minutes
- **Total**: ~110 minutes (1.8 hours)

---

## Notes

- Current test coverage is actually quite good for most modules
- Main gaps are in pearson_r.py (barely tested) and stability_checks.py (complex functions)
- Many missing lines are warning logs for non-numeric columns - easy to test
- Should focus effort on the two critical modules first
- Other modules are close to target and need minor additions
