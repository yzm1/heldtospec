# Changelog

All notable changes to Quivra will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Versioning Strategy

Quivra follows **Semantic Versioning** (SemVer 2.0.0):
- **0.x.y**: Pre-1.0 development releases (breaking changes allowed in minor versions)
- **0.2.0**: First tested release (TestPyPI validation, feature complete)
- **1.0.0**: Stable production release (after real-world testing, API stability guarantees)
- **MAJOR.x.y**: Incompatible API changes
- **x.MINOR.y**: Backward-compatible functionality additions
- **x.y.PATCH**: Backward-compatible bug fixes

Current milestone: **0.2.0** testing & validation → **1.0.0** stable production

## [Unreleased]

### Added
- GitHub Actions CI pipeline with multi-version Python testing (3.10-3.13)
- Makefile for common dev tasks
- CHANGELOG.md for tracking project changes
- Parquet file format support
- Remote URL support (S3/HTTP) for CSV and Parquet
- `--validate` dry-run mode
- Semantic exit codes (0=success, 1=error, 2=config error, 3=threshold violation)
- JSON and CSV output formats (in addition to markdown)
- `--list-metrics` command
- Rich error messages with helpful suggestions
- Environment variable substitution in config files
- Threshold-based quality gates
- New metrics: ColumnStddev, ColumnMin, ColumnMax, ColumnMedian, ColumnCardinality, DuplicateRowCount
- Performance documentation (docs/PERFORMANCE.md)
- Debugging guide (docs/DEBUGGING.md)
- Contributing guide (CONTRIBUTING.md)
- Security policy (SECURITY.md)
- Code of Conduct (CODE_OF_CONDUCT.md)
- Pre-commit hooks configuration
- Benchmark data generator script
- Test directory reorganization (unit/, integration/, e2e/)
- E2E test suite with 13 comprehensive CLI tests (task 6.3.1-6.3.5)
- Registry enhancement: `@register` decorator now accepts `description` parameter (task 3.2.1)
- Registry enhancement: `@register` decorator now accepts `param_schema` parameter for parameterized metrics (task 3.2.2)
- CLI `--list-metrics` now displays parameter schema information
- 23 new unit tests for registry enhancements (description + param_schema)
- Config model enhancement: Support for parameterized metrics in YAML (task 3.2.3)
- New `ParameterizedMetric` Pydantic model and `MetricSpec` union type for flexible metric specification
- Backward compatible: both string metrics (`row_count`) and parameterized metrics (`{name: regex_match, parameters: {...}}`) supported
- Parameter validation against metric `param_schema` at config load time
- 26 new unit tests for config model parameter support
- Helper functions: `parse_metric_spec()`, `get_all_metrics_from_task()`, `validate_metric_parameters()`

### Fixed
- Typos in test filenames (`__initi__.py` → `__init__.py`)
- Typo in test data file (`samaple_basic.csv` → `sample_basic.csv`)
- Removed all TODO/FIXME comments from source code

### Changed
- Disabled builder module until Phase 5 (broken imports for Dataset, Estimator, FileSpec)
- Set `BUILDER_AVAILABLE = False` flag in cli.py with clear error message
- Ruff configuration updated to use `lint.*` keys (removed deprecation warnings)
- CLI help text refactored into dedicated help_text module
- Version bumped to 0.2.0 (pre-1.0 development milestone)

### Breaking Changes
- **Strategy Names**: Old strategy names (`column_global`, `slice_column_iterative`, `grouped_column_iterative`, `slice_aggregate`) are deprecated in favor of shorter aliases (`columns`, `grouped`, `aggregate`). Old names still work but emit deprecation warnings. Will be removed in v2.0.0.
- **Import Paths**: `from quivra.view_strategies import ...` is deprecated. Use `from quivra.views.strategies import ...` or `from quivra.views import ...` instead. Old import path still works with deprecation warning.
- **Builder Module**: Interactive builder (`quivra build`) temporarily disabled pending Phase 5 refactoring. Will return in a future release.
- **Module Organization**: Internal module structure reorganized (`view_strategies.py` → `views/strategies.py`, `views/legacy.py` added for compatibility). Public API remains compatible.

## [0.1.0] - 2025-XX-XX

### Added
- Initial release
- YAML-based configuration for data quality pipelines
- Polars-powered lazy evaluation
- Built-in metrics: null percentage, uniqueness, mean, stability
- View strategies: column_global, grouped_column_iterative, etc.
- CLI interface with markdown output
- Support for CSV and JSON file formats
- Dataset joins via join rules
- Custom metric registration via `@register` decorator
