# E2E Test Suite Planning Doc (Task 6.3.1)

## Objective
Create comprehensive end-to-end tests for the Quivra CLI that validate the full pipeline from config loading to output generation.

## Scope
**Primary Goal**: Create `tests/e2e/test_cli_basic_flow.py` with foundational E2E tests that exercise the complete CLI workflow.

**Success Criteria**:
- ✅ Tests run via subprocess (realistic CLI invocation)
- ✅ Cover happy path: config → execution → output
- ✅ Test multiple output formats (CSV, JSON, markdown)
- ✅ Verify exit codes match expected values
- ✅ Validate output structure and content
- ✅ Use realistic test data and configs

## Architecture

### Test Structure
```python
# tests/e2e/test_cli_basic_flow.py

import subprocess
import json
import tempfile
from pathlib import Path
import pytest

# Test fixtures for data and configs
# Test functions for various E2E scenarios
# Helper functions for CLI invocation and output validation
```

### Test Fixtures Needed
1. **Temporary directories**: For test data and output files
2. **Sample CSV data**: Realistic dataset for testing
3. **Sample JSON data**: For JSON input testing
4. **Config files**: Various YAML configs for different scenarios

### Test Coverage

#### Test 1: Basic CSV Pipeline
- Load CSV → Apply metrics → Output to stdout
- Validate: exit code 0, output contains expected metrics

#### Test 2: Output Formats
- Same pipeline, different formats: CSV, JSON, markdown
- Validate: each format produces valid output

#### Test 3: Output to File
- Pipeline with `--out results.csv`
- Validate: file created, contains correct data

#### Test 4: Validate-Only Mode
- Run with `--validate` flag
- Validate: exit code 0, no execution, only validation

#### Test 5: List Metrics
- Run with `--list-metrics`
- Validate: outputs all registered metrics

## Implementation Plan

### Step 1: Create Test Directory Structure
```bash
tests/
  e2e/
    __init__.py          # (may already exist)
    test_cli_basic_flow.py  # New file
    fixtures/            # Test data directory
      sample_data.csv
      basic_config.yaml
```

### Step 2: Implement Test Fixtures
```python
@pytest.fixture
def temp_test_dir():
    """Temporary directory for test files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yield Path(tmpdir)

@pytest.fixture
def sample_csv_file(temp_test_dir):
    """Create sample CSV file for testing."""
    csv_path = temp_test_dir / "data.csv"
    csv_path.write_text("""id,group,value
1,A,10
2,A,20
3,B,30
4,B,40
5,C,50
""")
    return csv_path

@pytest.fixture
def basic_config_file(temp_test_dir, sample_csv_file):
    """Create basic config YAML."""
    config_path = temp_test_dir / "config.yaml"
    config_content = f"""
data_sources:
  - name: test_data
    files:
      - alias: main
        path: "{sample_csv_file}"

analysis_tasks:
  - name: basic_checks
    dataset: test_data
    view: column_global
    default_metrics:
      - row_count
      - column_null_percentage
      - column_mean
"""
    config_path.write_text(config_content)
    return config_path
```

### Step 3: Implement Helper Functions
```python
def run_quivra_cli(*args, input_text=None, timeout=30):
    """Run quivra CLI and return result."""
    cmd = ["python", "-m", "quivra"] + list(args)
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        input=input_text
    )
    return result

def assert_valid_json_output(output_str):
    """Validate that output is valid JSON."""
    data = json.loads(output_str)
    assert isinstance(data, list)
    return data

def assert_valid_csv_output(output_str):
    """Validate that output is valid CSV."""
    lines = output_str.strip().split('\n')
    assert len(lines) >= 2  # Header + at least one data row
    return lines
```

### Step 4: Implement Core Tests
```python
def test_basic_csv_pipeline(basic_config_file):
    """Test basic CSV load → metrics → stdout."""
    result = run_quivra_cli("-c", str(basic_config_file))
    
    assert result.returncode == 0
    assert "row_count" in result.stdout
    assert "column_null_percentage" in result.stdout
    # Should have results for columns: id, group, value
    assert result.stdout.count("row_count") >= 1

def test_output_format_json(basic_config_file, temp_test_dir):
    """Test JSON output format."""
    output_file = temp_test_dir / "output.json"
    result = run_quivra_cli(
        "-c", str(basic_config_file),
        "--format", "json",
        "--out", str(output_file)
    )
    
    assert result.returncode == 0
    assert output_file.exists()
    
    data = json.loads(output_file.read_text())
    assert isinstance(data, list)
    assert len(data) > 0
    assert "metric" in data[0]
    assert "value" in data[0]

def test_validate_only_mode(basic_config_file):
    """Test --validate flag."""
    result = run_quivra_cli("-c", str(basic_config_file), "--validate")
    
    assert result.returncode == 0
    # Should not contain actual metric results
    assert "validated successfully" in result.stdout.lower() or len(result.stdout) < 100

def test_list_metrics():
    """Test --list-metrics command."""
    result = run_quivra_cli("--list-metrics")
    
    assert result.returncode == 0
    assert "row_count" in result.stdout
    assert "column_mean" in result.stdout
```

### Step 5: Additional Validation Tests
```python
def test_missing_config_file():
    """Test error handling for missing config."""
    result = run_quivra_cli("-c", "nonexistent.yaml")
    
    assert result.returncode != 0
    assert "not found" in result.stderr.lower() or "error" in result.stderr.lower()

def test_output_file_creation(basic_config_file, temp_test_dir):
    """Test that output file is created correctly."""
    output_file = temp_test_dir / "results.csv"
    result = run_quivra_cli(
        "-c", str(basic_config_file),
        "--out", str(output_file)
    )
    
    assert result.returncode == 0
    assert output_file.exists()
    assert output_file.stat().st_size > 0
```

## Risk Assessment

### Risks
1. **Subprocess Timeout**: Long-running tests may timeout
   - Mitigation: Set reasonable timeout (30s default)
   
2. **Platform-Specific Issues**: Path handling on Windows/Linux
   - Mitigation: Use pathlib.Path for cross-platform compatibility
   
3. **Test Isolation**: Tests may interfere with each other
   - Mitigation: Use temporary directories per test
   
4. **CLI Changes**: Future CLI changes may break tests
   - Mitigation: Focus on stable interface, use subprocess for realistic testing

### Non-Goals (Out of Scope)
- ❌ Testing internal implementation details
- ❌ Unit testing of individual functions
- ❌ Performance benchmarking (separate task)
- ❌ Testing all edge cases (unit tests cover those)

## Dependencies
- ✅ `0.3.2`: Development tools (pytest) - COMPLETED
- ✅ Existing CLI implementation in `src/quivra/cli.py`
- ✅ Sample configs in `examples/` for reference

## Unblocked Downstream Tasks
Once 6.3.1 is complete, these tasks become unblocked:
- 6.3.2: E2E test for CSV → JSON pipeline
- 6.3.3: E2E test for threshold violations
- 6.3.4: E2E test for invalid config errors
- 6.3.5: E2E test for --list-metrics
- 6.3.6-6.3.8: Additional E2E scenarios

## Acceptance Criteria
- [ ] E2E test file exists at `tests/e2e/test_cli_basic_flow.py`
- [ ] At least 5 E2E tests implemented
- [ ] All tests pass on first run
- [ ] Tests use subprocess for realistic CLI invocation
- [ ] Tests clean up temporary files
- [ ] Tests are documented with clear docstrings

## Estimated Effort
- Planning: 10 minutes ✓
- Implementation: 30-40 minutes
- Testing & Validation: 10 minutes
- **Total: ~1 hour**
