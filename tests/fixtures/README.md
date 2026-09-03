# Test fixtures

This directory contains reusable test data files and configuration files used across multiple test suites.

## Purpose

Fixtures provide standardized, version-controlled test assets that:
- Ensure consistent test data across unit, integration, and E2E tests
- Reduce duplication of config files and test datasets
- Document expected data formats and schemas
- Enable rapid test creation with ready-to-use samples

## Directory structure

```
fixtures/
├── configs/          # YAML configuration files for testing
│   ├── minimal.yaml      # Minimal valid config
│   ├── full_featured.yaml # All features enabled
│   ├── with_joins.yaml   # Multi-source joins
│   ├── with_thresholds.yaml # Quality thresholds
│   └── invalid/          # Intentionally broken configs
├── data/             # Sample datasets
│   ├── basic.csv         # Simple tabular data
│   ├── nested.json       # Nested JSON structures
│   ├── with_nulls.csv    # Missing value scenarios
│   ├── large_sample.parquet # Performance testing data
│   └── invalid/          # Malformed data files
└── outputs/          # Expected output examples (for validation)
    ├── basic_report.json
    └── threshold_violations.json
```

## Usage in tests

```python
import pytest
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_basic_config():
    config_path = FIXTURES_DIR / "configs" / "minimal.yaml"
    result = run_heldtospec(config_path)
    assert result.exit_code == 0


@pytest.fixture
def sample_data():
    return FIXTURES_DIR / "data" / "basic.csv"
```

## Guidelines

- **Keep fixtures small**: Large test data slows down tests
- **Document purpose**: Add comments explaining what each fixture tests
- **Version control**: All fixtures should be committed to git
- **Realistic data**: Use data patterns that mimic real-world scenarios
- **Invalid fixtures**: Keep valid and invalid test cases in separate groups

## Maintenance

When adding new fixtures:
1. Place in appropriate subdirectory (configs, data, outputs)
2. Use descriptive filenames that indicate the test scenario
3. Add inline comments or companion `.md` files for complex fixtures
4. Update this README if adding new categories
