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
└── configs/                     # YAML configuration files for testing
    ├── valid_minimal.yaml           # Minimal valid config
    ├── valid_full_featured.yaml     # All features enabled
    ├── valid_with_joins.yaml        # Multi-source joins
    ├── valid_with_thresholds.yaml   # Quality thresholds
    ├── valid_column_metrics.yaml    # Column-specific metric rules
    └── invalid/                     # Intentionally broken configs
```

The configs read sample datasets from `tests/data/`, such as
`tests/data/sample_basic.csv`. Their paths are relative to the repository
root. See [configs/README.md](configs/README.md) for what each
config covers.

## Usage in tests

```python
import pytest
from pathlib import Path

import heldtospec

TESTS_DIR = Path(__file__).parent
FIXTURES_DIR = TESTS_DIR / "fixtures"


def test_basic_config():
    config_path = FIXTURES_DIR / "configs" / "valid_minimal.yaml"
    result = heldtospec.validate(str(config_path))
    assert result.exit_code == 0


@pytest.fixture
def sample_data():
    return TESTS_DIR / "data" / "sample_basic.csv"
```

## Guidelines

- **Keep fixtures small**: Large test data slows down tests
- **Document purpose**: Add comments explaining what each fixture tests
- **Version control**: All fixtures should be committed to git
- **Realistic data**: Use data patterns that mimic real-world scenarios
- **Invalid fixtures**: Keep valid and invalid test cases in separate groups

## Maintenance

When adding new fixtures:
1. Put configs under `configs/`, broken ones under `configs/invalid/`, and shared datasets in `tests/data/`
2. Use descriptive filenames that indicate the test scenario
3. Add inline comments or companion `.md` files for complex fixtures
4. Update this README if adding new categories
