# Changelog

All notable changes to Lydite will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Versioning Strategy

Lydite follows **Semantic Versioning** (SemVer 2.0.0):
- **0.x.y**: Pre-1.0 development versions; minor versions may contain documented breaking changes
- **0.3.0**: Current package version under development
- **MAJOR.x.y**: Incompatible API changes
- **x.MINOR.y**: Backward-compatible functionality additions
- **x.y.PATCH**: Backward-compatible bug fixes

No public package release has been published yet. Versioned entries below the
Unreleased section record internal development milestones, not published
artifacts. The first publication will be selected only after the pre-release
gate and a TestPyPI rehearsal pass; no release date is committed.

## [Unreleased]

### Added

- Canonical, versioned `ValidationResult` output shared by the library, CLI,
  history, hooks, and configured output actions.
- Immutable semantic execution planning with deterministic plugin identities,
  plan hashes, source binding, and preflight metric/scope compatibility checks.
- Explicit column, slice, and predictor/target metric input modes.
- Blocking line, branch, and changed-line coverage gates; reproducible package
  builds; installed-artifact smoke tests; API-boundary checks; SBOM and
  provenance generation; and scheduled streaming-memory tests.
- A structural maintainability gate for module size, function size, and branch
  density, enforced locally and in CI.
- Strict static typing now covers the core and every bundled extension package.
- Boundver v3 behavior, boundary, compatibility, and exact release-integrity
  slices, plus separate trusted-publishing paths for TestPyPI and PyPI.

### Changed

- **The project was renamed to Lydite.** Every public name changed with it:

  | Surface | Before | After |
  |---|---|---|
  | Python package | `quivra` | `lydite` |
  | Console script | `quivra` | `lydite` |
  | Companion packages | `quivra-stats`, `quivra-ml`, `quivra-llm` | `lydite-stats`, `lydite-ml`, `lydite-llm` |
  | Plugin entry-point groups | `quivra.metrics`, `quivra.loaders`, `quivra.outputs`, `quivra.scopes`, `quivra.hooks`, `quivra.ingest` | the same six under `lydite.` |
  | Environment variables | `QUIVRA_*` | `LYDITE_*` |
  | Schema cache | `~/.cache/quivra/schemas` | `~/.cache/lydite/schemas` |
  | Local state | `.quivra/baselines`, `.quivra/history.db` | `.lydite/...` |
  | Default config name | `quivra.yaml` | `lydite.yaml` |

  No compatibility shim is provided and none is planned: no package was ever
  published under the old name, so there is nothing installed to keep working.
  A third-party plugin built against `quivra.*` entry points must re-declare
  them under `lydite.*` to be discovered.

  Entries below this section were written before the rename and were rewritten
  to the new name along with the rest of the tree. They describe the API as it
  is named now, not as it was named at the time.

- Data loading, degradation, timeouts, cancellation, required actions, and exit
  precedence now fail closed while preserving independent partial work.
- Core and satellite packages use a shared, version-aware plugin contract with
  deterministic discovery and duplicate-name rejection.
- Satellite wheels are tested across Python 3.10–3.14, with separate sdist
  installation checks. `lydite-stats` is retained as a direct-import
  compatibility package while configured statistical metrics remain owned by
  core.
- Documentation examples, CLI inventories, config schema, metric inventory,
  plugin scaffold, and public imports are checked against the implementation.
- Blocking performance checks compare the base and proposed commits on the
  same runner, dependency environment, generated inputs, and filesystem rather
  than treating a machine-specific snapshot as a portable performance budget.
- Obsolete implementation plans and internal audit transcripts were removed;
  the repository now ships only current guides and accepted decision records.

### Fixed

- Correctness defects across joins, inference, migrations, streaming readers,
  schema caching, scope metadata, metric null/NaN handling, thresholds,
  configured outputs, history, and generated test data.
- Output renderers now consume the canonical result shape and preserve hostile
  or unusual user values without markup injection or secret disclosure.
- Help and version commands no longer emit empty-cleanup diagnostics, and
  config-only validation points users to the real `--validate` option.

### Security

- Secrets and credential-bearing URLs are redacted by default in logs and
  output failures, and untrusted values are escaped at renderer boundaries.
- Dependency auditing and CodeQL are blocking CI gates; release artifacts carry
  checksums, an SBOM, and build provenance attestations.
- Replaced the AGPL-licensed `exrex` core dependency with BSD-licensed `rstr`
  for deterministic regex-based synthetic data generation.

## [0.3.0] - 2026-01-10

### Added
- **Slack Output Plugin**: New `SlackOutput` capability for sending validation alerts to Slack channels via webhooks.
- **Volume Anomaly Metric**: New `volume_anomaly` check for detecting unexpected row count changes with tolerance support.
- Comprehensive FEATURES.md documentation
- Updated all example configs with modern terminology
- `lydite.testing` module for simplified plugin development and testing

### Changed
- **Terminology Standardization**:
  - `analysis_task` → `task_name` in output columns
  - `analysis_tasks` → `validate` in config (alias still supported)
  - `data_sources` → `sources` in config (alias still supported)
  - `default_metrics` → `checks` in config (alias still supported)
  - `view_strategy` → `scope` in config (alias still supported)
- DevContainer updated to use pinned Python 3.13 image for reproducibility
- Documentation updated to reflect v0.3.0 terminology across all user-facing docs

### Fixed
- **Inference Generator**: Fixed parameter scaling logic for `column_null_percentage` and `column_uniqueness_percentage` in generated configurations.
- Critical indentation bug in CLI main.py that prevented proper metric discovery
- Column ordering in output (task_name now consistently first)
- Repository cleanup: removed stale benchmark artifacts and loose git objects

## [0.2.0] - 2026-01-07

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
- E2E test suite with 13 comprehensive CLI tests
- Registry enhancement: `@register` decorator now accepts `description` parameter
- Registry enhancement: `@register` decorator now accepts `param_schema` parameter
- CLI `--list-metrics` now displays parameter schema information
- Config model enhancement: Support for parameterized metrics in YAML
- New `ParameterizedMetric` Pydantic model and `MetricSpec` union type
- Parameter validation against metric `param_schema` at config load time
- Helper functions: `parse_metric_spec()`, `get_all_metrics_from_task()`, `validate_metric_parameters()`
- Config v0.2 format with automatic migration from v0.1
- Cross-table references for metrics like referential integrity
- Scopes system (replacing view strategies)
- Output plugins architecture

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
- **Strategy Names**: Old strategy names (`column_global`, `slice_column_iterative`) are deprecated in favor of scope names (`each_column`, `per_group`). Old names still work but emit warnings.
- **Import Paths**: `from lydite.view_strategies import ...` is deprecated. Use `from lydite.views.strategies import ...` instead.
- **Builder Module**: Interactive builder (`lydite --build-config`) temporarily disabled pending refactoring.

## [0.1.0] - 2025-06-10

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
