# Configuration Fixtures

This directory contains sample YAML configuration files for testing Quivra's configuration loading, validation, and error handling.

## Structure

```
configs/
├── README.md                    # This file
├── valid_minimal.yaml           # Minimal valid config (1 dataset, 1 estimator)
├── valid_full_featured.yaml     # All features: joins, thresholds, column_metrics
├── valid_with_thresholds.yaml   # Quality thresholds with min/max rules
├── valid_with_joins.yaml        # Multi-file joins (inner, left, outer)
├── valid_column_metrics.yaml    # Column-specific metric rules with regex
└── invalid/                     # Intentionally broken configs
    ├── missing_file.yaml        # References non-existent data file
    ├── bad_metric.yaml          # Uses unregistered metric name
    ├── bad_join.yaml            # Invalid join column reference
    ├── malformed_yaml.yaml      # Syntax errors (indentation, missing colons)
    ├── missing_required.yaml    # Missing required fields (name, dataset, view)
    └── bad_view_strategy.yaml   # Invalid view strategy name
```

## Valid Configuration Patterns

### Minimal Config
The simplest valid configuration with required fields only:
- 1 dataset with 1 file source
- 1 estimator with 1 metric

### Full-Featured Config
Demonstrates all Quivra features:
- Multiple datasets with joins
- Column selection, renaming, row filtering
- Multiple estimators with different view strategies
- Default metrics and column-specific metrics (with regex patterns)
- Quality thresholds (global and per-column)
- Custom metric packages

### Threshold Config
Shows quality gate patterns:
- Global thresholds applied to all metrics
- Column-specific thresholds for targeted validation
- Min/max value constraints

### Join Config
Multi-source data integration:
- Inner, left, right, outer joins
- Multiple file formats (CSV + JSON)
- Column selection before join

## Invalid Configuration Patterns

### File Errors
- **missing_file.yaml**: References `path: /nonexistent/file.csv`
- Expected error: `FileNotFoundError` or validation error

### Metric Errors
- **bad_metric.yaml**: Uses `metrics: [non_existent_metric]`
- Expected error: Metric not found in registry

### Join Errors
- **bad_join.yaml**: References column that doesn't exist in join
- Expected error: Invalid join column reference

### YAML Syntax Errors
- **malformed_yaml.yaml**: Broken indentation, missing colons
- Expected error: YAML parse error

### Schema Validation Errors
- **missing_required.yaml**: Missing `name` or `dataset` field
- **bad_view_strategy.yaml**: Invalid `view: invalid_strategy_name`
- Expected error: Pydantic validation error

## Usage in Tests

```python
import pytest
from pathlib import Path
from quivra.cli.config_loader import load_configs_from_paths
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.validator import validate_config

FIXTURES = Path(__file__).parent / "fixtures" / "configs"

def test_valid_minimal():
    config = load_configs_from_paths([FIXTURES / "valid_minimal.yaml"])
    assert len(config.data_sources) == 1
    assert len(config.analysis_tasks) == 1

def test_invalid_bad_metric():
    # Loading only parses and merges. An unknown metric is a *validation*
    # error, not a load error - `load_configs_from_paths` accepts this file
    # without complaint. Only the schema-level breakages
    # (malformed_yaml, missing_required, bad_view_strategy) raise ConfigError
    # at load time.
    discover_and_load_all_metrics()
    config = load_configs_from_paths([FIXTURES / "invalid" / "bad_metric.yaml"])
    result = validate_config(config)
    assert [i for i in result.errors if i.severity == "error"]
```

## Maintenance Notes

- All valid configs should be loadable without errors
- All invalid configs should raise specific, predictable exceptions
- Update fixtures when config schema changes
- Keep paths relative to `tests/data/` or use `tests/fixtures/data/`
- Document expected error types in invalid config comments

## These fixtures are exercised

`tests/unit/test_config_fixtures.py` loads and validates every file here: each
`valid_*.yaml` must validate clean, and each `invalid/*.yaml` must be rejected
either at load or at validation. Before that test existed nothing referenced
this directory, and four of the five "valid" fixtures had quietly stopped being
valid - they referenced a metric named `column_std` (it is `column_stddev`) and
columns that the sample data no longer has.
