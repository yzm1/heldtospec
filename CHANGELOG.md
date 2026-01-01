# Changelog

All notable changes to Quivra will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- GitHub Actions CI pipeline
- Makefile for common dev tasks
- CHANGELOG.md for tracking project changes

### Fixed
- Typos in test filenames (`__initi__.py` → `__init__.py`)
- Typo in test data file (`samaple_basic.csv` → `sample_basic.csv`)

### Changed
- Disabled builder module until Phase 5 (broken imports for Dataset, Estimator, FileSpec)
- Set `BUILDER_AVAILABLE = False` flag in cli.py with clear error message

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
