# End-to-End Tests

This directory contains end-to-end (E2E) tests that verify the complete HeldToSpec pipeline from start to finish.

## Purpose

E2E tests simulate real-world usage scenarios by:
- Running the complete CLI with actual config files
- Testing full data ingestion → analysis → output pipeline flows
- Verifying integration between all system components
- Ensuring realistic user workflows function correctly

## Test Structure

E2E tests should:
- Use subprocess to invoke `python -m heldtospec.cli` with real arguments
- Create temporary config files and test data
- Verify exit codes, stdout/stderr output, and generated files
- Test error handling with invalid inputs
- Cover critical user journeys (basic analysis, joins, thresholds, etc.)

## Example Test Scenarios

- **Basic Pipeline**: CSV load → quality metrics → JSON output
- **Threshold Violations**: Config with thresholds → exit code 3
- **Invalid Config**: Bad YAML → helpful error message
- **Multi-source Join**: Join two datasets → analyze combined data
- **Remote Sources**: S3/HTTP data loading (with mocks)
- **Output Formats**: Test all output formats (markdown, JSON, CSV, parquet)

## Running E2E Tests

```bash
# Run all E2E tests
pytest tests/e2e/ -v

# Run specific E2E test file
pytest tests/e2e/test_cli_basic_flow.py -v

# Run with coverage
pytest tests/e2e/ --cov=heldtospec --cov-report=term-missing
```

## Notes

- E2E tests are typically slower than unit/integration tests
- They provide high confidence that the system works as a whole
- Keep E2E tests focused on critical user paths
- Use integration tests for component-level verification
