# Plan: Property Tests for Null-Handling Metrics (21.2.5)

## Objective
Add Hypothesis property tests ensuring core metrics tolerate nulls without crashing.

## Scope
- Create tests/property/ with property tests for null-handling metrics.
- Focus on numeric column metrics that already claim to ignore nulls.

## Non-Goals
- Expanding to string/temporal metrics (tracked in 21.2.7/21.2.8).
- Changing metric implementations.

## Test Targets
- ColumnNullPercentage
- ColumnUniquenessPercentage
- ColumnMean
- ColumnStddev
- ColumnMin
- ColumnMax
- ColumnMedian
- ColumnSum

## Implementation Steps
1. Create tests/property/__init__.py for discovery.
2. Add tests/property/test_null_handling_metrics.py.
3. Use st_float_values from tests/conftest.py to generate null-bearing lists.
4. Assert metrics return MetricResult without errors.

## Risks & Mitigations
- **Runtime**: Keep sizes and max examples bounded.
- **Schema errors**: Enforce Float64 schema for numeric metrics.

## Validation
- Ensure tests import and collect successfully.
- Property tests pass with existing metrics.
