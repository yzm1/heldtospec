# Planning Document: Evaluator.py Coverage Improvement (Task 6.2.4)

**Task**: Increase test coverage for `src/quivra/evaluator.py` from 58% to 85%

**Current Status**: 
- **Coverage**: 58% (135/232 lines covered)
- **Target**: 85% (≈197 lines covered)
- **Gap**: +27% (+62 lines needed)
- **Missing Lines**: 29-54, 67, 71, 75, 81-96, 157-164, 166-170, 201, 207-210, 216-239, 251, 254-259, 262-267, 279-282, 316-319, 327-330, 360-391, 443-459, 465-468, 473-489, 499-506, 520, 535-537

## 1. Analysis: What is evaluator.py?

The evaluator module is responsible for:
- Running analysis tasks on data slices
- Executing metrics on data views
- Handling metric errors and results
- Managing column-specific metrics
- Aggregating results across slices

## 2. Current Test Coverage

Existing test files:
- `tests/unit/test_evaluator_helpers.py` - Tests for helper functions
- `tests/unit/test_evaluator_parameter_injection.py` - Tests for parameter passing
- `tests/integration/test_pipeline_flow.py` - Integration tests using evaluator

## 3. Missing Coverage Areas

Based on line numbers, likely uncovered areas:
1. **Lines 29-54**: Initialization/setup code, possibly error handling
2. **Lines 67, 71, 75, 81-96**: Early logic, possibly validation
3. **Lines 157-164, 166-170**: Mid-function logic, possibly edge cases
4. **Lines 201, 207-210**: Specific error paths
5. **Lines 216-239**: Large block - likely complex logic or error handling
6. **Lines 251, 254-259, 262-267**: Multiple small gaps - edge cases
7. **Lines 279-282**: Small gap - specific condition
8. **Lines 316-319, 327-330**: Small gaps - error paths
9. **Lines 360-391**: Large block - major uncovered functionality
10. **Lines 443-459, 465-468, 473-489**: Multiple gaps - various error paths
11. **Lines 499-506, 520, 535-537**: Final gaps - cleanup/edge cases

## 4. Strategy

### Phase 1: Understand the Code
- Read evaluator.py in detail
- Identify main functions and their responsibilities
- Map missing lines to specific functions/features

### Phase 2: Categorize Missing Coverage
- Error handling paths
- Edge cases (empty data, missing columns, etc.)
- Configuration validation
- Metric execution failures
- Result aggregation edge cases

### Phase 3: Write Targeted Tests
Priority order:
1. **Easy wins**: Simple error paths and validation (lines 67, 71, 75, 201, 251, etc.)
2. **Core functionality**: Main execution paths (lines 216-239, 360-391)
3. **Error handling**: Metric failures, data errors (lines 443-489)
4. **Edge cases**: Unusual configurations, empty results (remaining gaps)

### Phase 4: Verify Coverage
- Run tests and check coverage improvement
- Ensure no regressions
- Document any intentionally uncovered code (e.g., abstract methods, defensive code)

## 5. Implementation Plan

### Step 1: Read and Map (Analysis)
- Read evaluator.py lines 1-100
- Read evaluator.py lines 100-200
- Read evaluator.py lines 200-300
- Read evaluator.py lines 300-400
- Read evaluator.py lines 400-550
- Create function-to-line mapping

### Step 2: Identify Test Gaps
- Compare with existing tests
- List specific scenarios not covered
- Prioritize by impact (error handling > edge cases)

### Step 3: Write Tests
- Create test cases for uncovered paths
- Focus on realistic scenarios
- Ensure tests are maintainable

### Step 4: Validate
- Run full test suite
- Check coverage improvement
- Verify no regressions

## 6. Success Criteria

- ✅ Coverage increases from 58% to ≥85%
- ✅ All new tests pass
- ✅ No existing tests break
- ✅ Tests cover realistic error scenarios
- ✅ Code remains maintainable

## 7. Risks and Mitigations

**Risk**: Some code may be defensive/unreachable
**Mitigation**: Document any intentionally uncovered code, consider if it should be removed

**Risk**: Tests may be fragile if they test implementation details
**Mitigation**: Focus on behavior and contracts, not implementation

**Risk**: Coverage ≠ quality
**Mitigation**: Ensure tests validate correct behavior, not just execute code

## 8. Timeline

- Analysis: 15 minutes
- Test writing: 30-45 minutes
- Validation: 10 minutes
- **Total**: ~1 hour
