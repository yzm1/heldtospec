# Quivra Task Tracker

**Status**: In Progress (v0.2.0 Development)
**Last Updated**: 2026-01-03

**Progress**: 251/455 tasks complete (55.2%)

**Release Strategy**:
- **v0.2.0**: Complete all Should/Could tasks → Tag & upload to TestPyPI for validation
- **v1.0.0**: After real-world testing and feedback, promote to stable production release

---

## How to Use This Tracker

- **ID**: Unique task identifier (Phase.Priority.SequenceNumber)
- **Description**: Task title and brief summary
- **Dependencies**: Task IDs that must complete first
- **Related Info**: Links to roadmap sections, code files, or external resources
- **Complexity**: Low / Medium / High
- **Priority**: Must / Should / Could / Won't
- **Status**: not-started / in-progress / completed / blocked
- **Owner**: (leave blank until assigned)

---

## Phase 0: Foundation & Maintenance (Week 1)

### Critical Path: Typos & CI/CD Setup

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 0.1.1 | Fix `tests/cli/__initi__.py` → `tests/cli/__init__.py` | None | ROADMAP Phase 0.1 | Low | Must | completed | A1 |
| 0.1.2 | Fix `tests/integration/__initi__.py` → `tests/integration/__init__.py` | None | ROADMAP Phase 0.1 | Low | Must | completed | A1 |
| 0.1.3 | Fix `tests/metrics/__initi__.py` → `tests/metrics/__init__.py` | None | ROADMAP Phase 0.1 | Low | Must | completed | A1 |
| 0.1.4 | Fix `tests/data/samaple_basic.csv` → `tests/data/sample_basic.csv` | None | ROADMAP Phase 0.1 | Low | Must | completed | A1 |
| 0.2.1 | Remove dead `builder` module references from `cli.py` | 0.1.1-0.1.4 | ROADMAP Phase 0.2, src/quivra/cli.py | Low | Must | completed | A1 |
| 0.2.2 | Set `BUILDER_AVAILABLE = False` flag in cli.py until Phase 5 | 0.2.1 | ROADMAP Phase 0.2 | Low | Must | completed | A1 |
| 0.3.1 | Create `Makefile` with dev targets (install-dev, test, lint, etc.) | None | ROADMAP Phase 0.3 | Low | Should | completed | A2 |
| 0.3.2 | Update `pyproject.toml` dev extras with pytest, hypothesis, ruff | None | ROADMAP Phase 0.3, pyproject.toml | Medium | Must | completed | A2 |
| 0.4.1 | Create `.github/workflows/ci.yml` for GitHub Actions | None | ROADMAP Phase 0.4 | Medium | Must | completed | A2 |
| 0.4.2 | Add test job to CI (Python 3.10, 3.11, 3.12, 3.13) | 0.4.1 | ROADMAP Phase 0.4 | Low | Must | completed | A2 |
| 0.4.3 | Add lint/typecheck jobs to CI (ruff, mypy) | 0.4.1 | ROADMAP Phase 0.4 | Low | Must | completed | A2 |
| 0.4.4 | Add codecov integration to CI pipeline | 0.4.1 | ROADMAP Phase 0.4 | Low | Should | completed | A1 |
| 0.5.1 | Create `CHANGELOG.md` with standard format | None | ROADMAP Phase 0.5, CHANGELOG template | Low | Should | completed | A1 |

---

## Phase 1: Data Source Expansion (Weeks 2-3)

### Critical Path: File Format Support

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 1.1.1 | Implement `_read_parquet()` in src/quivra/ingest.py | 0.3.2 | ROADMAP Phase 1.1 | Low | Must | completed | A2 |
| 1.1.2 | Add `.parquet`, `.pq`, `.parq` extensions to `_LOADERS` dict | 1.1.1 | ROADMAP Phase 1.1 | Low | Must | completed | A2 |
| 1.1.3 | Write unit tests for Parquet loading (local files) | 1.1.2 | tests/unit/test_ingest_parquet.py | Medium | Must | completed | A2 |
| 1.1.4 | Test Parquet with various data types (int, float, string, date) | 1.1.3 | ROADMAP Phase 1.1 | Medium | Should | completed | A2 |
| 1.2.1 | Add `_is_remote_path()` function to detect s3://, http://, etc. | 0.3.2 | ROADMAP Phase 1.2 | Low | Must | completed | A2 |
| 1.2.2 | Add `_get_extension()` function to handle URL query params | 1.2.1 | ROADMAP Phase 1.2 | Low | Must | completed | A2 |
| 1.2.3 | Update `load_file()` to route remote URLs to Polars s3://, http:// handlers | 1.2.1, 1.2.2 | ROADMAP Phase 1.2, src/quivra/ingest.py | Medium | Must | completed | A2 |
| 1.2.4 | Add error handling for network/auth failures with clear messages | 1.2.3 | ROADMAP Phase 1.2 | Medium | Should | completed | A1 |
| 1.2.5 | Document S3/HTTP setup (AWS credentials, env vars) in README | 1.2.3 | docs/README.md, ROADMAP Phase 1.2 | Low | Should | completed | A2 |
| 1.2.6 | Integration test: Load S3 CSV with mocked s3fs | 1.2.3 | tests/integration/test_remote_sources.py | Medium | Should | completed | A1 |
| 1.3.1 | Create optional dependency extra `quivra[db]` in pyproject.toml | 0.3.2 | ROADMAP Phase 1.3, pyproject.toml | Low | Could | completed | A2 |
| 1.3.2 | Add `connectorx>=0.3` to `quivra[db]` optional dependencies | 1.3.1 | ROADMAP Phase 1.3 | Low | Could | completed | A2 |
| 1.3.3 | Document PostgreSQL support (connection strings, credentials) | 1.3.2 | docs/README.md, ROADMAP Phase 1.3 | Low | Could | completed | A2 |
| 1.3.4 | Placeholder: Database connection handler (implement Phase 1.1) | 1.3.2 | ROADMAP Phase 1.3 | High | Could | completed | A2 |
| 1.4.1 | Create custom exception hierarchy: `DataIngestError`, `RemoteSourceError` | 0.3.2 | src/quivra/errors.py | Low | Should | completed | A1 |
| 1.4.2 | Implement detailed error messages for file not found (suggest similar files) | 1.4.1 | src/quivra/ingest.py | Low | Should | completed | A1 |
| 1.4.3 | Implement network error handling with retry guidance | 1.4.1 | src/quivra/ingest.py | Medium | Should | completed | A1 |
| 1.4.4 | Create schema caching to avoid re-inferring on every run | 0.3.2 | src/quivra/ingest.py | Medium | Could | completed | A1 |
| 1.4.5 | Implement column name validation (detect duplicates, special chars) | 0.3.2 | src/quivra/ingest.py | Low | Should | completed | A1 |
| 1.5.1 | Create `src/quivra/ingest/loaders.py` with loader registry pattern | 1.1.1, 1.2.3 | src/quivra/ingest/loaders.py | Medium | Should | completed | A2 |
| 1.5.2 | Implement pluggable loader architecture for custom formats (parquet plugins) | 1.5.1 | src/quivra/ingest/loaders.py | Medium | Could | completed | A1 |
| 1.5.3 | Document how to write a custom loader plugin | 1.5.2 | docs/plugins.md | Low | Should | completed | A1 |

---

## Phase 2: Robustness & User Experience (Weeks 3-4)

### Critical Path: Validation, Errors, Output

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 2.1.1 | Extract environment variable substitution logic from config loading | 0.3.2 | ROADMAP Phase 2.1 | Medium | Should | completed | A2 |
| 2.1.2 | Update `RootConfig` model to handle `${VAR_NAME}` syntax | 2.1.1 | src/quivra/config.py, ROADMAP Phase 2.1 | Medium | Should | completed | A2 |
| 2.1.3 | Write tests for env var substitution (present, missing, default values) | 2.1.2 | tests/unit/test_config_env_vars.py | Medium | Should | completed | A2 |
| 2.2.1 | Add `--validate` / `--dry-run` CLI flag | 0.3.2 | ROADMAP Phase 2.2, src/quivra/cli.py | Medium | Must | completed | A2 |
| 2.2.2 | Implement validation logic: schema check, join key validation, metric existence | 2.2.1 | ROADMAP Phase 2.2 | Medium | Must | completed | A2 |
| 2.2.3 | Test `--validate` catches missing join keys | 2.2.2 | tests/unit/test_cli_validate.py | Low | Must | completed | A2 |
| 2.2.4 | Test `--validate` catches unknown metrics | 2.2.2 | tests/unit/test_cli_validate.py | Low | Must | completed | A2 |
| 2.2.5 | Refactor validator into granular functions (`validate_data_source`, `validate_analysis_task`) | 2.2.2 | src/quivra/validator.py | Low | Should | completed | A1 |
| 2.2.6 | Update `validate_config` to use granular functions | 2.2.5 | src/quivra/validator.py | Low | Should | completed | A1 |
| 2.2.7 | Implement schema caching for large files to improve performance | 1.4.4 | src/quivra/schema_cache.py | Medium | Should | completed | A1 |
| 2.3.1 | Add `rich>=13.0` to dependencies for formatted output | 0.3.2 | pyproject.toml, ROADMAP Phase 2.3 | Low | Should | completed | A1 |
| 2.3.2 | Create rich error formatting module: `src/quivra/cli/errors.py` | 2.3.1 | ROADMAP Phase 2.3 | Medium | Should | completed | A1 |
| 2.3.3 | Replace bare exceptions with rich error panels (ConfigError, ValueError) | 2.3.2 | src/quivra/cli.py, ROADMAP Phase 2.3 | Medium | Should | completed | A1 |
| 2.3.4 | Test rich error output contains helpful suggestions | 2.3.3 | tests/unit/test_cli_error_formatting.py | Low | Should | completed | A1 |
| 2.4.1 | Add output format options to CLI: `--format json / csv / markdown / parquet` | 0.3.2 | ROADMAP Phase 2.4, src/quivra/cli.py | Medium | Should | completed | A1 |
| 2.4.2 | Implement JSON output formatter | 2.4.1 | src/quivra/cli/output.py | Medium | Should | completed | A1 |
| 2.4.3 | Implement CSV output formatter | 2.4.1 | src/quivra/cli/output.py | Medium | Should | completed | A1 |
| 2.4.4 | Keep markdown as default output format | 2.4.1 | src/quivra/cli/output.py | Low | Should | completed | A1 |
| 2.5.1 | Define semantic exit codes: 0 (success), 1 (error), 2 (config), 3 (threshold) | 0.3.2 | ROADMAP Phase 2.5 | Low | Must | completed | A1 |
| 2.5.2 | Update `evaluator.py` to return exit code based on threshold violations | 2.5.1 | src/quivra/evaluator.py, ROADMAP Phase 2.5 | Medium | Must | completed | A1 |
| 2.5.3 | Update CLI to propagate exit codes from evaluator | 2.5.2 | src/quivra/cli.py | Low | Must | completed | A1 |
| 2.5.4 | Test exit code 0 on success | 2.5.3 | tests/unit/test_cli_exit_codes.py | Low | Must | completed | A1 |
| 2.5.5 | Test exit code 3 on threshold violation | 2.6.1 | tests/unit/test_cli_exit_codes.py | Low | Must | completed | A1 |
| 2.6.1 | Add `thresholds` key to AnalysisTask config model | 2.5.1 | src/quivra/config.py, ROADMAP Phase 2.6 | Low | Should | completed | A1 |
| 2.6.2 | Implement threshold comparison logic in evaluator | 2.6.1 | src/quivra/evaluator.py, ROADMAP Phase 2.6 | Medium | Should | completed | A1 |
| 2.6.3 | Test threshold violations are detected and reported | 2.6.2 | tests/unit/test_thresholds.py | Medium | Should | completed | A1 |

---

## Phase 3: Metrics Expansion (Weeks 4-5)

### Critical Path: New Metrics, Parameterization, Discovery

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 3.1.1 | Add `--list-metrics` CLI command with metric names and descriptions | 0.3.2 | ROADMAP Phase 3.1, src/quivra/cli.py | Low | Must | completed | A1 |
| 3.1.2 | Display all registered metrics with `--list-metrics` | 3.1.1 | src/quivra/registry.py, ROADMAP Phase 3.1 | Medium | Must | completed | A1 |
| 3.1.3 | Test `--list-metrics` output format and completeness | 3.1.2 | tests/unit/test_cli_list_metrics.py | Low | Must | completed | A1 |
| 3.2.1 | Enhance `@register` decorator to accept `description` parameter | 0.3.2 | src/quivra/registry.py, ROADMAP Phase 3.2 | Medium | Should | completed | A1 |
| 3.2.2 | Enhance `@register` decorator to accept `param_schema` for parameterized metrics | 3.2.1 | src/quivra/registry.py, ROADMAP Phase 3.2 | Medium | Should | completed | A1 |
| 3.2.3 | Update config model to support metric parameters in YAML | 3.2.2 | src/quivra/config.py, ROADMAP Phase 3.2 | Medium | Should | completed | A1 |
| 3.2.4 | Test parameterized metric invocation (regex_match with pattern) | 3.2.3 | src/quivra/evaluator.py, tests/unit/test_evaluator_parameter_injection.py | Medium | Should | completed | A1 |
| 3.3.1 | Implement `ColumnStddev` metric | 0.3.2 | src/metrics/basic_stats.py, ROADMAP Phase 3.3 | Low | Should | completed | A2 |
| 3.3.2 | Implement `ColumnMin` metric | 0.3.2 | src/metrics/basic_stats.py | Low | Should | completed | A2 |
| 3.3.3 | Implement `ColumnMax` metric | 0.3.2 | src/metrics/basic_stats.py | Low | Should | completed | A2 |
| 3.3.4 | Implement `ColumnMedian` metric | 0.3.2 | src/metrics/basic_stats.py | Low | Should | completed | A2 |
| 3.3.5 | Implement `ColumnPercentile` metric (parameterized, e.g., p=95) | 3.2.2 | src/metrics/basic_stats.py, ROADMAP Phase 3.3 | Medium | Should | completed | A1 |
| 3.3.6 | Implement `RegexMatch` metric (parameterized with pattern) | 3.2.2 | src/metrics/validity_checks.py, ROADMAP Phase 3.3 | Medium | Should | completed | A1 |
| 3.3.7 | Implement `RangeCheck` metric (parameterized with min/max) | 3.2.2 | src/metrics/validity_checks.py, ROADMAP Phase 3.3 | Medium | Should | completed | A1 |
| 3.3.8 | Implement `EnumCheck` metric (parameterized with allowed values) | 3.2.2 | src/metrics/validity_checks.py, ROADMAP Phase 3.3 | Medium | Should | completed | A1 |
| 3.3.9 | Implement `UniqueKeyCheck` metric (parameterized with column list) | 3.2.2 | src/metrics/validity_checks.py, ROADMAP Phase 3.3 | Medium | Should | completed | A1 |
| 3.3.10 | Implement `DuplicateRowCount` metric | 0.3.2 | src/metrics/completeness.py, ROADMAP Phase 3.3 | Low | Could | completed | A1 |
| 3.3.11 | Implement `TypeMismatch` metric (categorical vs numeric) | 0.3.2 | src/metrics/validity_checks.py, ROADMAP Phase 3.3 | Medium | Could | completed | A1 |
| 3.3.12 | Write tests for all 11 new metrics | 3.3.1-3.3.11 | tests/metrics/test_metrics_*.py | High | Should | completed | A1 |

---

## Phase 4: Views Simplification (Weeks 5-6)

### Critical Path: Strategy Consolidation, Aliases, Filtering

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 4.1.1 | Rename `view_strategies.py` to `views/strategies.py` and refactor module | 0.3.2 | ROADMAP Phase 4.1, src/quivra/views/ | Medium | Should | completed | A1 |
| 4.1.2 | Create strategy alias map: `columns`, `grouped`, `aggregate` | 4.1.1 | ROADMAP Phase 4.1, src/quivra/views/strategies.py | Low | Should | completed | A1 |
| 4.1.3 | Add deprecation warnings for old names: `slice_column_iterative`, etc. | 4.1.2 | src/quivra/views/strategies.py, ROADMAP Phase 4.1 | Low | Should | completed | A1 |
| 4.1.4 | Update config model to accept both old and new strategy names | 4.1.3 | src/quivra/config.py | Medium | Should | completed | A1 |
| 4.1.5 | Test alias resolution in config loading | 4.1.4 | tests/unit/test_view_aliases.py | Medium | Should | completed | A1 |
| 4.2.1 | Add `strategy_options.columns` field to AnalysisTask for column filtering | 0.3.2 | src/quivra/config.py, ROADMAP Phase 4.2 | Medium | Should | completed | A1 |
| 4.2.2 | Add `strategy_options.exclude_columns` field for column exclusion | 4.2.1 | src/quivra/config.py | Low | Should | completed | A1 |
| 4.2.3 | Implement regex-based column filtering in strategies | 4.2.1 | src/quivra/views/strategies.py, ROADMAP Phase 4.2 | Medium | Should | completed | A1 |
| 4.2.4 | Test column filtering with regex pattern `^score_.*$` | 4.2.3 | tests/unit/test_column_filtering.py | Medium | Should | completed | A1 |
| 4.2.5 | Test column exclusion works correctly | 4.2.4 | tests/unit/test_column_filtering.py | Low | Should | completed | A1 |
| 4.3.1 | Consolidate 5 strategies into 4 with aliases | 4.1.2 | ROADMAP Phase 4.3, src/quivra/views/strategies.py | Medium | Should | completed | A1 |
| 4.3.2 | Simplify strategy logic: remove dead code, improve readability | 4.3.1 | src/quivra/views/strategies.py | Medium | Should | completed | A1 |
| 4.3.3 | Ensure backward compatibility with old strategy names | 4.3.2 | tests/integration/test_backward_compat.py | Medium | Should | completed | A1 |

---

## Phase 5: Documentation & Builder (Weeks 6-7)

### Critical Path: README, Examples, Interactive Builder

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 5.1.1 | Create comprehensive `docs/GETTING_STARTED.md` | 1.1.3, 1.2.3 | ROADMAP Phase 5.1 | Medium | Should | completed | A1 |
| 5.1.2 | Update main `README.md` with quick-start (5-minute setup) | 5.1.1 | README.md, ROADMAP Phase 5.1 | Medium | Must | completed | A1 |
| 5.1.3 | Add examples to README: CSV, Parquet, S3 sources | 5.1.2 | README.md, ROADMAP Phase 5.1 | Medium | Should | completed | A1 |
| 5.1.4 | Create `docs/METRICS.md` documenting all built-in metrics | 3.3.12 | docs/METRICS.md, ROADMAP Phase 5.1 | Medium | Should | completed | A1 |
| 5.1.5 | Create `docs/CUSTOM_METRICS.md` with implementation guide | 3.3.12 | docs/CUSTOM_METRICS.md, ROADMAP Phase 5.1 | Medium | Should | completed | A1 |
| 5.1.6 | Create `docs/CONFIG_REFERENCE.md` with all YAML options | 0.3.2, 2.6.1 | docs/CONFIG_REFERENCE.md, ROADMAP Phase 5.1 | Medium | Should | completed | A1 |
| 5.2.1 | Create 6+ example config files in `examples/` directory | 5.1.1 | examples/*.yaml, ROADMAP Phase 5.2 | Medium | Should | completed | A1 |
| 5.2.2 | Example: Basic CSV quality checks | 5.2.1 | examples/ex_basic_csv.yaml | Low | Should | completed | A1 |
| 5.2.3 | Example: S3 Parquet with thresholds | 5.2.1 | examples/ex_s3_parquet.yaml | Low | Should | completed | A1 |
| 5.2.4 | Example: Multi-dataset join quality | 5.2.1 | examples/ex_join_quality.yaml | Low | Should | completed | A1 |
| 5.2.5 | Example: Custom metrics integration | 5.2.1 | examples/ex_custom_metrics.yaml | Low | Should | completed | A1 |
| 5.2.6 | Example: Parameterized metrics (regex, range checks) | 5.2.1 | examples/ex_parameterized.yaml | Low | Should | completed | A1 |
| 5.2.7 | Example: Threshold-based quality gates for CI/CD | 5.2.1 | examples/ex_ci_gates.yaml | Low | Should | completed | A1 |
| 5.3.1 | Update CLI `--help` text for all commands | 0.3.2, 2.2.1 | src/quivra/cli.py, ROADMAP Phase 5.3 | Low | Should | completed | A1 |
| 5.3.2 | Create `src/quivra/cli/help_text.py` for rich help formatting | 5.3.1 | src/quivra/cli/help_text.py, ROADMAP Phase 5.3 | Low | Should | completed | A1 |
| 5.3.3 | Add command examples to `--help` output | 5.3.2 | src/quivra/cli.py | Low | Should | completed | A1 |
| 5.4.1 | Add `questionary>=2.1.0` to dependencies | 0.3.2 | pyproject.toml, ROADMAP Phase 5.4 | Low | Should | completed | A1 |
| 5.4.2 | Create `src/quivra/builder/interactive.py` module | 5.4.1 | ROADMAP Phase 5.4 | High | Should | completed | A1 |
| 5.4.3 | Implement interactive data source builder (questionary prompts) | 5.4.2 | src/quivra/builder/interactive.py, ROADMAP Phase 5.4 | High | Should | completed | A1 |
| 5.4.4 | Implement interactive analysis task builder | 5.4.2 | src/quivra/builder/interactive.py, ROADMAP Phase 5.4 | High | Should | completed | A1 |
| 5.4.5 | Implement YAML generation from interactive responses | 5.4.3 | src/quivra/builder/interactive.py, ROADMAP Phase 5.4 | Medium | Should | completed | A1 |
| 5.4.6 | Add `--build-config` CLI command to invoke builder | 5.4.5 | src/quivra/cli.py, ROADMAP Phase 5.4 | Low | Should | completed | A1 |
| 5.4.7 | Update `BUILDER_AVAILABLE` flag to True once implemented | 5.4.6 | src/quivra/cli.py | Low | Should | completed | A1 |
| 5.4.8 | Test `--build-config` generates valid YAML | 5.4.7 | tests/unit/test_builder.py | Medium | Should | completed | A1 |
| 5.4.9 | Create builder progress indicators (colored output, checkmarks) | 5.4.2 | src/quivra/builder/interactive.py | Low | Should | completed | A1 |
| 5.4.10 | Implement builder help text for each step (data source, metrics, thresholds) | 5.4.2 | src/quivra/builder/interactive.py | Low | Should | completed | A1 |
| 5.4.11 | Add builder preview of generated config before save | 5.4.5 | src/quivra/builder/interactive.py | Low | Should | completed | A1 |
| 5.4.12 | Implement builder mode for editing existing config | 5.4.2 | src/quivra/builder/interactive.py | Medium | Could | completed | A1 |

---

## Phase 6: Testing & Quality Assurance (Weeks 7-8)

### Critical Path: Coverage, Test Organization, Test Types

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 6.1.1 | Reorganize tests into `unit/`, `integration/`, `e2e/` directories | 0.3.2 | tests/, ROADMAP Phase 6.1 | Low | Should | completed | A1 |
| 6.1.2 | Move `test_config.py` to `tests/unit/test_config.py` | 6.1.1 | tests/unit/test_config.py | Low | Should | completed | A1 |
| 6.1.3 | Move `test_ingest_helpers.py` to `tests/unit/test_ingest.py` | 6.1.1 | tests/unit/test_ingest.py | Low | Should | completed | A1 |
| 6.1.4 | Move `test_metric_loader.py` to `tests/unit/test_metric_loader.py` | 6.1.1 | tests/unit/test_metric_loader.py | Low | Should | completed | A1 |
| 6.1.5 | Create `tests/e2e/` directory structure | 6.1.1 | tests/e2e/ | Low | Should | completed | A1 |
| 6.1.6 | Create `tests/fixtures/` directory with sample data files | 6.1.1 | tests/fixtures/ | Low | Should | completed | A1 |
| 6.1.7 | Create comprehensive `conftest.py` with pytest fixtures | 0.3.2 | tests/conftest.py, ROADMAP Phase 6.1 | Medium | Should | completed | A1 |
| 6.1.8 | Implement `sample_csv_df`, `sample_json_df`, `sample_parquet_df` fixtures | 6.1.7 | tests/conftest.py | Low | Should | completed | A1 |
| 6.1.9 | Implement `temp_config_file`, `temp_csv_file` fixtures for test data | 6.1.7 | tests/conftest.py | Low | Should | completed | A1 |
| 6.1.10 | Implement `registry_cleanup` fixture to isolate metric tests | 6.1.7 | tests/conftest.py | Low | Should | completed | A1 |
| 6.1.11 | Create sample config fixtures in `tests/fixtures/configs/` | 6.1.6 | tests/fixtures/configs/*.yaml | Low | Should | completed | A1 |
| 6.1.12 | Create valid config fixtures (simple, complex, with thresholds) | 6.1.11 | tests/fixtures/configs/valid_*.yaml | Low | Should | completed | A1 |
| 6.1.13 | Create invalid config fixtures (missing files, bad metrics, bad joins) | 6.1.11 | tests/fixtures/configs/invalid_*.yaml | Low | Should | completed | A1 |
| 6.2.1 | Increase test coverage to 85%+ for core modules (config, ingest, evaluator) | 0.4.1 | pytest --cov, ROADMAP Phase 6.2 | High | Must | completed | A1 |
| 6.2.2 | Target: `config.py` 95% coverage | 6.2.1 | tests/unit/test_config.py | Medium | Must | completed | A1 |
| 6.2.3 | Target: `ingest.py` 90% coverage (including Parquet, remote) | 6.2.1, 1.1.3, 1.2.6 | tests/unit/test_ingest.py | Medium | Must | completed | A1 |
| 6.2.4 | Target: `evaluator.py` 85% coverage | 6.2.1 | tests/unit/test_evaluator.py | Medium | Must | completed | A1 |
| 6.2.5 | Target: `registry.py` 95% coverage | 6.2.1 | tests/unit/test_registry.py | Low | Must | completed | A1 |
| 6.2.6 | Target: `views.py` 85% coverage | 6.2.1 | tests/unit/test_views.py | Medium | Should | completed | A1 |
| 6.2.7 | Target: `view_strategies.py` 85% coverage | 6.2.1, 4.1.1 | tests/unit/test_view_strategies.py | Medium | Should | completed | A1 |
| 6.2.8 | Target: `cli.py` 80% coverage | 6.2.1 | tests/unit/test_cli.py, tests/e2e/test_cli_e2e.py | High | Should | completed | A1 |
| 6.2.9 | Target: metrics modules 90% coverage | 6.2.1 | tests/metrics/test_*.py | High | Must | completed | A1 |
| 6.3.1 | Create `tests/e2e/test_cli_basic_flow.py` (full pipeline) | 0.3.2 | ROADMAP Phase 6.3 | Medium | Should | completed | A1 |
| 6.3.2 | E2E test: CSV load → quality check → JSON output | 6.3.1 | tests/e2e/test_cli_basic_flow.py | Medium | Should | completed | A1 |
| 6.3.3 | E2E test: Threshold violation exits with code 3 | 6.3.1, 2.5.3 | tests/e2e/test_cli_basic_flow.py | Low | Should | completed | A1 |
| 6.3.4 | E2E test: Invalid config exits with helpful message | 6.3.1, 2.3.3 | tests/e2e/test_cli_basic_flow.py | Low | Should | completed | A1 |
| 6.3.5 | E2E test: `--list-metrics` returns all metrics | 6.3.1, 3.1.2 | tests/e2e/test_cli_basic_flow.py | Low | Should | completed | A1 |
| 6.4.1 | Add property-based tests using `hypothesis` | 0.3.2 | tests/unit/test_metrics_properties.py, ROADMAP Phase 6.4 | Medium | Could | completed | A1 |
| 6.4.2 | Property test: Null percentage always 0-100 | 6.4.1 | tests/unit/test_metrics_properties.py | Low | Could | completed | A1 |
| 6.4.3 | Property test: Mean matches Polars' built-in mean | 6.4.1 | tests/unit/test_metrics_properties.py | Low | Could | completed | A1 |
| 6.4.4 | Property test: Metric handles edge cases (NaN, Inf, None) | 6.4.1 | tests/unit/test_metrics_properties.py | Medium | Could | completed | A1 |

---

## Phase 7: Performance & Scalability (Week 8)

### Critical Path: Benchmarks, Memory, Lazy Evaluation

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 7.1.1 | Create `benchmarks/` directory structure | 0.3.2 | benchmarks/, ROADMAP Phase 7.1 | Low | Could | completed | A1 |
| 7.1.2 | Implement `benchmarks/bench_ingest.py` for file loading perf | 7.1.1 | benchmarks/bench_ingest.py, ROADMAP Phase 7.1 | Medium | Could | completed | A1 |
| 7.1.3 | Implement `benchmarks/bench_metrics.py` for per-metric timing | 7.1.1 | benchmarks/bench_metrics.py, ROADMAP Phase 7.1 | Medium | Could | completed | A1 |
| 7.1.4 | Create `benchmarks/generate_test_data.py` for large file generation | 7.1.1 | benchmarks/generate_test_data.py | Low | Could | completed | A1 |
| 7.1.5 | Add optional CI benchmark job to GitHub Actions | 0.4.1, 7.1.2 | .github/workflows/ci.yml, ROADMAP Phase 7.1 | Low | Could | completed | A1 |
| 7.2.1 | Replace unbounded `@functools.cache` with `@lru_cache(maxsize=32)` | 0.3.2 | src/quivra/ingest.py, ROADMAP Phase 7.2 | Low | Should | completed | A1 |
| 7.2.2 | Add environment variable `QUIVRA_FILE_CACHE_SIZE` for cache config | 7.2.1 | src/quivra/ingest.py, ROADMAP Phase 7.2 | Low | Should | completed | A1 |
| 7.2.3 | Implement `clear_file_cache()` function for long-running processes | 7.2.1 | src/quivra/ingest.py, ROADMAP Phase 7.2 | Low | Should | completed | A1 |
| 7.2.4 | Add `--no-cache` CLI flag to disable caching | 7.2.3 | src/quivra/cli.py, ROADMAP Phase 7.2 | Low | Should | completed | A1 |
| 7.3.1 | Document lazy evaluation best practices in `docs/PERFORMANCE.md` | 0.3.2 | docs/PERFORMANCE.md, ROADMAP Phase 7.3 | Low | Could | completed | A1 |
| 7.3.2 | Enforce lazy patterns in metric development guide | 7.3.1 | docs/CUSTOM_METRICS.md, ROADMAP Phase 7.3 | Low | Could | completed | A1 |
| 7.4.1 | Implement `stream_results_to_parquet()` for large output files | 0.3.2 | src/quivra/cli/output.py, ROADMAP Phase 7.4 | Medium | Could | completed | A1 |
| 7.4.2 | Add optional `--stream` flag for streaming output (for very large results) | 7.4.1 | src/quivra/cli.py, ROADMAP Phase 7.4 | Low | Could | completed | A1 |

---

## Phase 8: Release & Launch (Week 9)

### Critical Path: PyPI, Versioning, Announcement

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 8.1.1 | Finalize versioning strategy (SemVer 0.2 → 1.0) | 0.3.2 | ROADMAP Phase 8.1, pyproject.toml | Low | Must | completed | A1 |
| 8.1.2 | Set current version to 0.2.0 in `pyproject.toml` | 8.1.1 | pyproject.toml | Low | Must | completed | A1 |
| 8.1.3 | Verify version is 0.2.0 for testing release | 8.1.1 | pyproject.toml | Low | Must | completed | A1 |
| 8.2.1 | Pre-release checklist: All tests pass on Python 3.10-3.13 | 0.4.1, 6.2.1 | ROADMAP Phase 8.2 | Low | Must | completed | A1 |
| 8.2.2 | Pre-release checklist: Ruff lint passes with zero warnings | 0.4.3 | ROADMAP Phase 8.2 | Low | Must | completed | A1 |
| 8.2.3 | Pre-release checklist: Mypy type check passes | 0.4.3 | ROADMAP Phase 8.2 | Low | Must | completed | A1 |
| 8.2.4 | Pre-release checklist: Coverage ≥ 80% reported by codecov | 0.4.4, 6.2.1 | ROADMAP Phase 8.2 | Low | Must | completed | A1 |
| 8.2.5 | Pre-release checklist: README has working quick-start | 5.1.2 | ROADMAP Phase 8.2, README.md | Low | Must | completed | A1 |
| 8.2.6 | Pre-release checklist: CHANGELOG.md is up to date | 0.5.1 | ROADMAP Phase 8.2, CHANGELOG.md | Low | Must | completed | A1 |
| 8.2.7 | Pre-release checklist: All CLI commands have `--help` | 5.3.1 | ROADMAP Phase 8.2, src/quivra/cli.py | Low | Must | completed | A1 |
| 8.2.8 | Pre-release checklist: Example configs work out of the box | 5.2.1-5.2.7 | ROADMAP Phase 8.2, examples/*.yaml | Low | Must | completed | A1 |
| 8.2.9 | Pre-release checklist: Contributing guide exists | 5.1.1 | ROADMAP Phase 8.2, CONTRIBUTING.md | Low | Should | completed | A1 |
| 8.3.1 | Package validation: `python -m build` produces valid wheel | 8.2.1 | ROADMAP Phase 8.3 | Low | Must | completed | |
| 8.3.2 | Package validation: Install from wheel in clean virtualenv | 8.3.1 | ROADMAP Phase 8.3 | Low | Must | completed | |
| 8.3.3 | Test PyPI: Upload to TestPyPI and verify install | 8.3.1 | ROADMAP Phase 8.3 | Low | Should | completed | |
| 8.3.4 | TestPyPI Release: Create git tag v0.2.0 | 8.3.3 | ROADMAP Phase 8.3 | Low | Must | completed | A1 |
| 8.3.5 | TestPyPI: Re-upload v0.2.0 after Should/Could tasks | 8.3.4, All Should/Could | ROADMAP Phase 8.3 | Low | Must | completed | A1 |
| 8.3.6 | Verify: `pip install --index-url https://test.pypi.org/simple/ quivra` works | 8.3.5 | ROADMAP Phase 8.3 | Low | Must | completed | A1 |
| 8.4.1 | Create GitHub Release with detailed changelog | 8.3.5, 8.2.6 | GitHub Releases, ROADMAP Phase 8.4 | Low | Should | not-started | |
| 8.4.2 | Announcement: Tweet/post on X with demo GIF | 8.4.1 | ROADMAP Phase 8.4 | Low | Should | not-started | |
| 8.4.3 | Announcement: Post on r/Python and r/dataengineering | 8.4.1 | ROADMAP Phase 8.4 | Low | Should | not-started | |
| 8.4.4 | Announcement: Submit to Python Weekly newsletter | 8.4.1 | ROADMAP Phase 8.4 | Low | Should | not-started | |
| 8.4.5 | Announcement: Submit PR to Awesome Polars list | 8.4.1 | ROADMAP Phase 8.4 | Low | Should | not-started | |

---

## Missing Implementation Details & Subtasks

### Phase 1 Extended Tasks (Data Source Edge Cases)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 1.2.7 | Implement JSON remote loading with eager path handling | 1.2.3 | ROADMAP Phase 1.2, src/quivra/ingest.py | Medium | Should | completed | A1 |
| 1.2.8 | Handle URL query parameters in remote file paths | 1.2.2 | ROADMAP Phase 1.2 | Low | Should | completed | A1 |
| 1.2.9 | Test remote CSV loading (HTTP with mocked requests) | 1.2.3 | tests/integration/test_remote_sources.py | Medium | Should | completed | A1 |
| 1.2.10 | Test GCS (gs://) and Azure (az://) path support | 1.2.3 | tests/integration/test_remote_sources.py | Low | Could | completed | A1 |
| 1.3.5 | Create new `src/quivra/ingest/db_source.py` module | 1.3.2 | ROADMAP Phase 1.3 | Medium | Could | completed | A1 |
| 1.3.6 | Extend `FileSource` model with optional `db` field (mutually exclusive with `path`) | 1.3.5 | src/quivra/config.py, ROADMAP Phase 1.3 | Medium | Could | completed | A1 |
| 1.3.7 | Implement database connection string parsing and validation | 1.3.6 | src/quivra/ingest/db_source.py, ROADMAP Phase 1.3 | Medium | Could | completed | A1 |

### Phase 2 Extended Tasks (Config, Validation, Error Handling)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 2.1.4 | Test env var substitution with missing variables (must-fail mode) | 2.1.2 | tests/unit/test_config_env_vars.py | Low | Should | completed | A2 |
| 2.1.5 | Test env var substitution with nested/repeated vars | 2.1.2 | tests/unit/test_config_env_vars.py | Low | Should | completed | A2 |
| 2.2.5 | Create `validate_data_source()` function with schema inference | 2.2.2 | src/quivra/cli/commands.py | Medium | Should | completed | A1 |
| 2.2.6 | Create `validate_analysis_task()` function with metric/join checks | 2.2.2 | src/quivra/cli/commands.py | Medium | Should | completed | A1 |
| 2.2.7 | Implement schema caching for large files (avoid re-reading during validation) | 2.2.5 | src/quivra/ingest.py | Medium | Should | completed | A1 |
| 2.3.5 | Create `src/quivra/cli/errors.py` module with QuivraUserError class | 2.3.2 | ROADMAP Phase 2.3 | Medium | Should | completed | A1 |
| 2.3.6 | Implement `suggest_similar()` function using difflib | 2.3.5 | src/quivra/cli/errors.py | Low | Should | completed | A1 |
| 2.3.7 | Implement rich Panel output for config errors | 2.3.5 | src/quivra/cli/errors.py | Low | Should | completed | A1 |
| 2.3.8 | Add error context tracking (file, line, field path) | 2.3.5 | src/quivra/config.py, src/quivra/cli/errors.py | Medium | Should | completed | A1 |
| 2.4.5 | Create `src/quivra/cli/output.py` module with OutputFormat enum | 2.4.1 | ROADMAP Phase 2.4 | Low | Should | completed | A1 |
| 2.4.6 | Implement markdown formatter (use tabulate library) | 2.4.5 | src/quivra/cli/output.py | Low | Should | completed | A1 |
| 2.4.7 | Implement JSON output (row-oriented and record-oriented) | 2.4.5 | src/quivra/cli/output.py | Low | Should | completed | A1 |
| 2.4.8 | Test output formats produce valid JSON/CSV | 2.4.7 | tests/unit/test_output_formats.py | Low | Should | completed | A1 |
| 2.5.6 | Define ExitCode constants in `src/quivra/errors.py` | 2.5.1 | src/quivra/errors.py, ROADMAP Phase 2.5 | Low | Must | completed | A1 |
| 2.6.3 | Create `ThresholdRule` Pydantic model with min/max fields | 2.6.1 | src/quivra/config.py, ROADMAP Phase 2.6 | Low | Should | completed | A1 |
| 2.6.4 | Create `ThresholdViolation` dataclass for reporting | 2.6.2 | src/quivra/evaluator.py, ROADMAP Phase 2.6 | Low | Should | completed | A1 |
| 2.6.5 | Implement threshold comparison logic for min/max/equality | 2.6.2 | src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 2.6.6 | Implement per-column threshold checking | 2.6.5 | src/quivra/evaluator.py, ROADMAP Phase 2.6 | Medium | Should | completed | A1 |
| 2.6.7 | Format threshold violation output with helpful diff display | 2.6.2 | src/quivra/cli/errors.py | Low | Should | completed | A1 |
| 2.7.1 | Create `ThresholdViolationRule` Pydantic model for threshold config | 2.6.1 | src/quivra/config.py | Low | Should | completed | A1 |
| 2.7.2 | Update config loading to substitute env vars before Pydantic validation | 2.1.2 | src/quivra/config/loader.py, ROADMAP Phase 2.1 | Medium | Should | completed | A1 |
| 2.7.3 | Create `ConfigLoader` class to orchestrate loading, validation, substitution | 2.7.2 | src/quivra/config/loader.py | Medium | Should | completed | A1 |
| 2.7.4 | Implement config merging for multiple `-c` config files | 2.7.3 | src/quivra/cli.py, ROADMAP | Medium | Should | completed | A1 |
| 2.7.5 | Test config merging with overlapping analysis tasks | 2.7.4 | tests/unit/test_config_merge.py | Medium | Should | completed | A1 |
| 2.8.1 | Create output serialization module for `MetricResult` → DataFrame | 3.5 (MetricResult) | src/quivra/cli/output.py | Medium | Should | completed | A1 |
| 2.8.2 | Implement JSON serialization of metrics with details and metadata | 2.8.1 | src/quivra/cli/output.py | Low | Should | completed | A1 |
| 2.8.3 | Implement CSV output with metric columns (metric, column, value, details) | 2.8.1 | src/quivra/cli/output.py | Low | Should | completed | A1 |

### Phase 3 Extended Tasks (Metric System) - Continued

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 3.3.19 | Implement `column_cardinality` metric (count of unique values) | 0.3.2 | src/metrics/completeness.py, ROADMAP Phase 3.4 | Low | Should | completed | A1 |
| 3.3.20 | Implement `column_length_stats` metric (min/max/avg string length) | 0.3.2 | src/metrics/basic_stats.py, ROADMAP Phase 3.4 | Medium | Should | completed | A1 |
| 3.1.4 | Implement metric discovery loading from registry | 3.1.2 | src/quivra/registry.py | Medium | Must | completed | A1 |
| 3.1.5 | Format metric list as rich-styled table output | 3.1.2 | src/quivra/cli/output.py | Low | Should | completed | A1 |
| 3.2.5 | Update registry to store MetricMetadata objects | 3.2.1 | src/quivra/registry.py | Medium | Should | completed | A1 |
| 3.2.6 | Create `MetricMetadata` dataclass with all fields | 3.2.1 | src/quivra/registry.py, ROADMAP Phase 3.2 | Low | Should | completed | A1 |
| 3.2.7 | Implement metric instantiation with parameter injection | 3.2.3 | src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 3.3.13 | Write integration tests for new metrics with real data | 3.3.12 | tests/integration/test_new_metrics.py | Medium | Should | completed | A1 |
| 3.3.14 | Test `ColumnMin` and `ColumnMax` with edge cases (nulls, empty) | 3.3.2, 3.3.3 | tests/metrics/test_basic_stats.py | Low | Should | completed | A1 |
| 3.3.15 | Test `ColumnPercentile` parameter handling (p=0-100) | 3.3.5 | tests/unit/metrics/test_metrics_basic_stats.py | Low | Should | completed | A1 |
| 3.3.16 | Test `RegexMatch` with various patterns (email, URL, etc.) | 3.3.6 | tests/unit/metrics/test_metrics_validity.py | Medium | Should | completed | A1 |
| 3.3.17 | Test `RangeCheck` with overlapping ranges | 3.3.7 | tests/unit/metrics/test_metrics_validity.py | Low | Should | completed | A1 |
| 3.3.18 | Test `EnumCheck` with missing allowed values | 3.3.8 | tests/unit/metrics/test_metrics_validity.py | Low | Should | completed | A1 |
| 3.4.1 | Create `MetricResult` dataclass with value, details, error, metadata fields | 0.3.2 | src/quivra/metric_result.py, ROADMAP Phase 3.5 | Low | Should | completed | A1 |
| 3.4.2 | Implement `MetricResult.from_legacy()` for backward compatibility | 3.4.1 | src/quivra/metric_result.py | Low | Should | completed | A1 |
| 3.4.3 | Implement `MetricResult.to_output_row()` for DataFrame serialization | 3.4.1 | src/quivra/metric_result.py | Low | Should | completed | A1 |
| 3.4.4 | Update all built-in metrics to return `MetricResult` | 3.3.1-3.3.11, 3.4.1 | src/metrics/*.py | Medium | Should | completed | A1 |
| 3.4.5 | Update evaluator to handle both `MetricResult` and legacy returns | 3.4.1 | src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 3.4.6 | Test legacy metrics still work (backward compat) | 3.4.5 | tests/integration/test_backward_compat.py | Low | Should | completed | A1 |
| 3.5.1 | Create metric category documentation in code (completeness, validity, etc.) | 3.2.6 | src/quivra/registry.py | Low | Should | completed | A1 |
| 3.5.2 | Implement metric capability matching for view strategies | 3.2.2 | src/quivra/capabilities.py, src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 3.5.3 | Test capability validation (incompatible metric/view combo fails gracefully) | 3.5.2 | tests/unit/test_capability_matching.py | Medium | Should | completed | A1 |

### Phase 4 Extended Tasks (View Strategies) - Continued

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 4.1.6 | Move legacy `views.py` to `views/legacy.py` for backward compat | 4.1.1 | src/quivra/views/legacy.py | Low | Should | completed | A1 |
| 4.1.7 | Create `views/__init__.py` re-exporting all strategies | 4.1.1 | src/quivra/views/__init__.py | Low | Should | completed | A1 |
| 4.2.6 | Implement `resolve_columns()` helper function | 4.2.3 | src/quivra/views/strategies.py | Medium | Should | completed | A1 |
| 4.2.7 | Test column filtering with overlapping patterns | 4.2.4 | tests/unit/test_column_filtering.py | Low | Should | completed | A1 |
| 4.2.8 | Test column range selection (inclusive bounds) | 4.2.4 | tests/unit/test_column_filtering.py | Low | Should | completed | A1 |
| 4.3.4 | Verify 5 strategies consolidate to 4 without capability loss | 4.3.1 | src/quivra/views/strategies.py, tests/ | Medium | Should | completed | A1 |
| 4.3.5 | Add deprecation warnings to logger output for old names | 4.1.3 | src/quivra/log.py | Low | Should | completed | A1 |

### Phase 5 Extended Tasks (Documentation, Builder)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 5.1.7 | Create `docs/GETTING_STARTED.md` with setup instructions | 1.1.3 | docs/GETTING_STARTED.md | Low | Should | completed | A1 |
| 5.1.8 | Create `docs/CUSTOM_METRICS.md` with @register decorator guide | 3.2.6 | docs/CUSTOM_METRICS.md, ROADMAP Phase 5.1 | Medium | Should | completed | A1 |
| 5.1.9 | Create `docs/CONFIG_REFERENCE.md` with all YAML schema | 0.3.2, 2.6.1, 4.2.1 | docs/CONFIG_REFERENCE.md | Medium | Should | completed | A1 |
| 5.1.10 | Create `docs/PERFORMANCE.md` with optimization guide | 7.3.1 | docs/PERFORMANCE.md | Low | Could | completed | A1 |
| 5.1.11 | Create `CONTRIBUTING.md` with dev setup, PR guidelines | 0.3.2 | CONTRIBUTING.md, ROADMAP Phase 5.1 | Low | Should | completed | A1 |
| 5.1.12 | Add project badges to README (PyPI version, coverage, license) | 8.3.5, 0.4.4 | README.md, ROADMAP Phase 5.1 | Low | Should | completed | A1 |
| 5.2.8 | Create example config file `examples/ex_basic.yaml` | 5.2.1 | examples/ex_basic.yaml | Low | Should | completed | A1 |
| 5.2.9 | Verify all 6 example configs are executable and correct | 5.2.1-5.2.7 | examples/*.yaml | Medium | Should | completed | A1 |
| 5.3.4 | Organize CLI help text by command (run, validate, list-metrics, build) | 5.3.1 | src/quivra/cli.py | Low | Should | completed | A1 |
| 5.4.9 | Implement questionary-based data source wizard | 5.4.2 | src/quivra/builder/interactive.py | High | Should | completed | A1 |
| 5.4.10 | Implement metric selection wizard in builder | 5.4.3 | src/quivra/builder/interactive.py | High | Should | completed | A1 |
| 5.4.11 | Implement threshold configuration in builder | 5.4.3 | src/quivra/builder/interactive.py | Medium | Should | completed | A1 |
| 5.4.12 | Test builder generates valid YAML (parse and validate) | 5.4.8 | tests/unit/test_builder.py | Medium | Should | completed | A1 |
| 5.1.13 | Update README and user-facing docs, ensure cross-linking | 5.1.1 | README.md, docs/ | Low | Must | not-started | |
| 5.1.14 | Ensure credit to Yali Zak-Malkin in docs | None | README.md, docs/ | Low | Must | not-started | |

### Phase 6 Extended Tasks (Testing Details)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 6.1.5 | Create `tests/e2e/` directory structure | 6.1.1 | tests/e2e/ | Low | Should | completed | A1 |
| 6.2.10 | Add missing tests for `capabilities.py` | 6.2.1 | tests/unit/test_capabilities.py | Low | Should | completed | A1 |
| 6.2.11 | Add missing tests for `dag.py` join validation | 6.2.1 | tests/unit/test_dag.py | Medium | Should | completed | A1 |
| 6.2.12 | Add missing tests for `metric_loader.py` discovery | 6.2.1 | tests/unit/test_metric_loader.py | Medium | Should | completed | A1 |
| 6.3.6 | E2E test: S3 source loads correctly (with mocked s3fs) | 6.3.1, 1.2.6 | tests/e2e/test_remote_sources.py | Medium | Should | completed | A1 |
| 6.3.7 | E2E test: Parquet → JSON output pipeline | 6.3.1, 1.1.3, 2.4.7 | tests/e2e/test_cli_basic_flow.py | Medium | Should | completed | A1 |
| 6.3.8 | E2E test: Custom metric registration and execution | 6.3.1, 3.2.6 | tests/e2e/test_custom_metrics.py | Medium | Should | completed | A1 |
| 6.4.5 | Property test: Edge cases (1-row data, all nulls, all same value) | 6.4.1 | tests/unit/test_metrics_properties.py | Medium | Could | completed | A1 |
| 6.4.6 | Property test: Parameterized metrics handle invalid params gracefully | 6.4.1, 3.2.7 | tests/unit/test_metrics_properties.py | Medium | Could | completed | A1 |

### Phase 7 Extended Tasks (Performance Optimization)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 7.1.6 | Run benchmarks on 10M row CSV and report throughput | 7.1.2 | benchmarks/bench_ingest.py | Low | Could | completed | A1 |
| 7.2.5 | Test cache eviction prevents unbounded memory growth | 7.2.1 | tests/unit/test_cache_eviction.py | Medium | Should | completed | A1 |
| 7.2.6 | Test `--no-cache` flag disables caching | 7.2.4 | tests/unit/test_cli_caching.py | Low | Should | completed | A1 |
| 7.3.3 | Document lazy evaluation pitfalls and best practices | 7.3.1 | docs/PERFORMANCE.md | Low | Could | completed | A1 |
| 7.4.3 | Test `--stream` flag produces correct large output | 7.4.2 | tests/unit/test_streaming_output.py | Medium | Could | completed | A1 |

### Phase 8 Extended Tasks (Release Verification)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 8.2.10 | Pre-release checklist: No unused imports | 0.4.3 | src/, tests/ | Low | Should | completed | A1 |
| 8.2.11 | Pre-release checklist: All test docstrings are descriptive | 6.1.1 | tests/ | Low | Should | completed | A1 |
| 8.2.12 | Pre-release checklist: CHANGELOG.md lists all breaking changes | 0.5.1 | CHANGELOG.md, ROADMAP Phase 8.2 | Low | Should | completed | A1 |
| 8.3.7 | Create MANIFEST.in for non-Python file inclusion | 8.3.1 | MANIFEST.in | Low | Should | completed | A1 |
| 8.3.8 | Verify LICENSE and NOTICE files are included in wheel | 8.3.1 | dist/quivra-*.whl | Low | Should | completed | A1 |
| 8.4.6 | Monitor first 5 GitHub Issues post-release and respond | 8.4.1 | GitHub Issues | Low | Should | not-started | |
| 8.4.7 | Record terminal demo GIF for announcements | 8.4.1 | README.md, ROADMAP Phase 8.4 | Low | Should | not-started | |
| 8.5.1 | Implement `quivra migrate-config` CLI command for v0.1→v1.0 migration | 4.1.3, 2.2.1 | src/quivra/cli.py, Appendix C | Medium | Should | completed | A1 |
| 8.5.2 | Test migrate-config converts deprecated view names to aliases | 8.5.1 | tests/unit/test_migrate_config.py | Low | Should | completed | A1 |
| 8.5.3 | Document migrate-config usage in README migration section | 8.5.1 | README.md | Low | Should | completed | A1 |

## Cross-Cutting Tasks (Not Phase-Specific)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| X.1.1 | Continuous: Monitor GitHub Issues for blocker bugs | None | GitHub Issues | Low | Must | not-started | |
| X.1.2 | Continuous: Respond to PRs within 24 hours | None | GitHub PRs | Low | Should | not-started | |
| X.2.1 | Review and apply code style consistently (ruff format) | 0.4.3 | src/, tests/ | Low | Should | completed | A1 |
| X.2.2 | Remove all `# TODO` and `# FIXME` comments before release | None | src/ | Low | Must | completed | A1 |
| X.2.3 | Update ruff config to use `lint.*` keys (remove deprecation warnings) | None | pyproject.toml | Low | Should | completed | A1 |
| X.3.1 | Keep ROADMAP.md in sync with task tracker | None | docs/ROADMAP_v1.md, TASK_TRACKER.md | Low | Should | completed | A1 |
| X.4.1 | Create src/quivra/config/ submodule and split config.py | 2.1.1, 2.1.2 | src/quivra/config/models.py, loader.py, validation.py | High | Should | completed | A1 |
| X.4.2 | Split cli.py into src/quivra/cli/ submodule (commands, output, errors) | 0.3.2, 2.2.1, 2.4.1, 2.3.2 | src/quivra/cli/commands.py, output.py, errors.py | High | Should | completed | A1 |
| X.4.3 | Reorganize src/quivra/ingest.py into ingest/ submodule | 1.1.1, 1.2.3, 1.3.5 | src/quivra/ingest/csv.py, json.py, parquet.py, remote.py | High | Should | completed | A1 |
| X.5.1 | Create comprehensive type hints for all public APIs | None | src/quivra/ | Medium | Should | completed | A1 |
| X.5.2 | Run mypy in strict mode on entire codebase | X.5.1 | src/ | Medium | Should | completed | A1 |
| X.6.1 | Document architectural decisions in ADR format | None | docs/ADR/ | Medium | Could | completed | A1 |
| X.6.2 | Create debugging guide for troubleshooting common issues | None | docs/DEBUGGING.md | Low | Could | completed | A1 |
| X.7.1 | Create `.pre-commit` hooks configuration (ruff, mypy, black) | 0.4.3 | .pre-commit-config.yaml | Low | Should | completed | A1 |
| X.7.2 | Add pre-commit hook for checking for TODO/FIXME comments | X.7.1 | .pre-commit-config.yaml | Low | Should | completed | A1 |
| X.7.3 | Create GitHub pull request template with checklist | None | .github/pull_request_template.md | Low | Should | completed | A1 |
| X.7.4 | Create issue templates (bug, feature, question) | None | .github/ISSUE_TEMPLATE/ | Low | Should | completed | A1 |
| X.8.1 | Create `SECURITY.md` with vulnerability disclosure policy | None | SECURITY.md | Low | Should | completed | A1 |
| X.8.2 | Add code of conduct to repository | None | CODE_OF_CONDUCT.md | Low | Should | completed | A1 |
| X.9.1 | Create performance baseline tests (store metrics in CI) | 7.1.2 | benchmarks/ | Medium | Could | completed | A1 |
| X.9.2 | Implement metrics regression detection (alert if throughput drops >10%) | X.9.1 | .github/workflows/ | Medium | Could | completed | A1 |
| X.10.1 | Create Docker image for Quivra (optional) | 8.3.5 | Dockerfile | Medium | Could | completed | A1 |
| X.10.2 | Publish Docker image to Docker Hub (optional) | X.10.1 | Docker Hub registry | Low | Could | not-started | |

---

## Phase 9: Code Quality Audit Fixes (2026-01-03)

### Critical Path: Type Errors (mypy failures)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.1.1 | Fix `registry.py:348` - type signature mismatch returning Any from Callable | None | src/quivra/registry.py | Low | Must | completed | A1 |
| 9.1.2 | Fix `stability_checks.py:65,292` - use `from polars.exceptions import PolarsError` | None | src/metrics/stability_checks.py | Low | Must | completed | A1 |
| 9.1.3 | Fix `stability_checks.py:154` - str-bytes-safe f-string issue | None | src/metrics/stability_checks.py | Low | Should | completed | A1 |
| 9.1.4 | Fix `stability_checks.py:375` - incompatible type assignment (str to float\|None) | None | src/metrics/stability_checks.py | Low | Must | completed | A1 |
| 9.1.5 | Fix `source_validation.py:25` - returning Any from function declared int\|None | None | src/metrics/network/source_validation.py | Low | Should | completed | A1 |
| 9.1.6 | Fix `source_validation.py:75` - use `from polars.exceptions import PolarsError` | None | src/metrics/network/source_validation.py | Low | Must | completed | A1 |

### Linting Issues (ruff)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.2.1 | Fix `stability_checks.py:376` - remove trailing whitespace (W293) | None | src/metrics/stability_checks.py | Low | Should | completed | A1 |
| 9.2.2 | Fix `builder/interactive.py:515,520,525` - use `contextlib.suppress(ValueError)` (SIM105) | None | src/quivra/builder/interactive.py | Low | Should | completed | A1 |
| 9.2.3 | Fix `config/models.py:40` - use `X \| Y` instead of `Union[X, Y]` (UP007) | None | src/quivra/config/models.py | Low | Should | completed | A1 |
| 9.2.4 | Fix `evaluator.py:535` - replace `yield` over `for` loop with `yield from` (UP028) | None | src/quivra/evaluator.py | Low | Should | completed | A1 |
| 9.2.5 | Fix `validator.py:193` - use `raise ... from err` or `raise ... from None` (B904) | None | src/quivra/validator.py | Low | Should | completed | A1 |

### Code Cleanup

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.3.1 | Change `logger.info("DEBUG: ...")` to `logger.debug(...)` in metric_loader.py | None | src/quivra/metric_loader.py:70,73,162,166 | Low | Should | completed | A1 |
| 9.3.2 | Add public API exports to empty `src/quivra/__init__.py` | None | src/quivra/__init__.py | Low | Could | completed | A1 |
| 9.3.3 | Investigate/fix metric double-registration warnings during test collection | None | src/quivra/registry.py, tests/ | Medium | Could | completed | A1 |

### Security & Documentation

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.4.1 | Add security warning in docs about `row_query` SQL expression execution | None | docs/CONFIG_REFERENCE.md, src/quivra/ingest/core.py:282 | Low | Should | completed | A1 |
| 9.4.2 | Add security warning in docs about custom metric code execution | None | docs/CUSTOM_METRICS.md, src/quivra/metric_loader.py | Low | Should | completed | A1 |
| 9.4.3 | Add warning about credentials in database URIs (avoid logging) | None | docs/CONFIG_REFERENCE.md, src/quivra/ingest/db.py | Low | Should | completed | A1 |

### Files to Remove (Debug/Temporary)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.5.1 | Remove `debug_schema_cache.py` - temporary debug script in repo root | None | /debug_schema_cache.py | Low | Must | completed | A1 |
| 9.5.2 | Remove `repro_loader.py` - temporary reproduction script in repo root | None | /repro_loader.py | Low | Must | completed | A1 |
| 9.5.3 | Fix typo: rename `examples/biews_condig.yaml` → `examples/views_config.yaml` | None | examples/biews_condig.yaml | Low | Should | completed | A1 |

### Files to Move/Consolidate

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.6.1 | Move `view_helpers.py` into `views/` submodule as `views/helpers.py` | None | src/quivra/view_helpers.py → src/quivra/views/helpers.py | Low | Should | completed | A1 |
| 9.6.2 | Remove deprecated `view_strategies.py` shim after updating internal imports | 9.6.3 | src/quivra/view_strategies.py | Low | Should | completed | A1 |
| 9.6.3 | Update `validator.py` to import from `views.strategies` instead of `view_strategies` | None | src/quivra/validator.py:12 | Low | Must | completed | A1 |
| 9.6.4 | Remove `views/legacy.py` after deprecation period (v1.0 or later) | None | src/quivra/views/legacy.py | Low | Could | not-started | |

### Documentation Cleanup

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.7.1 | Archive or remove completed PLAN_*.md files from docs/ | None | docs/PLAN_*.md (18 files) | Low | Could | completed | A1 |
| 9.7.2 | Move planning docs to `docs/plans/archive/` subdirectory | 9.7.1 | docs/plans/ | Low | Could | completed | A1 |
| 9.7.3 | Remove `docs/WORKSPACE_SYNC_ISSUE.md` if issue is resolved | None | docs/WORKSPACE_SYNC_ISSUE.md | Low | Should | completed | A1 |

### Build Artifacts (verify .gitignore)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 9.8.1 | Verify `dist/` directory is in .gitignore and not committed | None | dist/, .gitignore | Low | Should | completed | A1 |
| 9.8.2 | Verify `htmlcov/` directory is in .gitignore and not committed | None | htmlcov/, .gitignore | Low | Should | completed | A1 |
| 9.8.3 | Verify `src/quivra.egg-info/` is in .gitignore and not committed | None | src/quivra.egg-info/, .gitignore | Low | Should | completed | A1 |

---

## Phase 10: API Simplification & Major Refactoring (v1.1+)

### 10.1 Rename View Strategies to `scope:`

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.1.1 | Design new `scope:` vocabulary mapping (each_column, per_group, table, column_range, correlation) | None | docs/ADR/ | Low | Should | completed | A1 |
| 10.1.2 | Update config model to accept `scope:` as alias for `view:` | 10.1.1 | src/quivra/config/models.py | Medium | Should | completed | A1 |
| 10.1.3 | Update config model to accept `group_by:` and `order_by:` as top-level options | 10.1.2 | src/quivra/config/models.py | Medium | Should | completed | A1 |
| 10.1.4 | Add deprecation warnings for old `view:` terminology | 10.1.2 | src/quivra/config/loader.py | Low | Should | completed | A1 |
| 10.1.5 | Update all example configs to use new `scope:` vocabulary | 10.1.2 | examples/*.yaml | Low | Should | not-started | |
| 10.1.6 | Update documentation with new `scope:` terminology | 10.1.5 | docs/CONFIG_REFERENCE.md, docs/GETTING_STARTED.md | Low | Should | not-started | |

### 10.2 Add `expr:` Check for Inline Polars Expressions

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.2.1 | Implement `expr_check` metric using `pl.sql_expr()` | None | src/metrics/validity_checks.py | Medium | Should | not-started | |
| 10.2.2 | Support boolean expressions (all rows must match) | 10.2.1 | src/metrics/validity_checks.py | Medium | Should | not-started | |
| 10.2.3 | Support scalar expressions (return computed value) | 10.2.1 | src/metrics/validity_checks.py | Medium | Should | not-started | |
| 10.2.4 | Add `expr:` shorthand syntax in YAML config | 10.2.1 | src/quivra/config/models.py | Medium | Should | not-started | |
| 10.2.5 | Add security documentation for `expr:` (same model as `row_query`) | 10.2.1 | docs/CONFIG_REFERENCE.md | Low | Should | not-started | |
| 10.2.6 | Write tests for expr_check with various expression types | 10.2.1 | tests/unit/test_expr_check.py | Medium | Should | not-started | |
| 10.2.7 | Add examples showing common expr patterns | 10.2.1 | examples/ex_expr_checks.yaml | Low | Should | not-started | |

### 10.3 Split LLM/ML/Stats into Optional Packages

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.3.1 | Create `quivra-ml` package structure with linreg_r2, pearson_r, sklearn checks | None | packages/quivra-ml/ | Medium | Should | not-started | |
| 10.3.2 | Move `src/metrics/ml/` to `quivra-ml` package | 10.3.1 | src/metrics/ml/ → packages/quivra-ml/ | Low | Should | not-started | |
| 10.3.3 | Move `src/metrics/pearson_r.py`, `linreg_r2.py` to `quivra-ml` | 10.3.1 | src/metrics/ | Low | Should | not-started | |
| 10.3.4 | Create `quivra-llm` package structure | None | packages/quivra-llm/ | Medium | Should | not-started | |
| 10.3.5 | Move `src/metrics/llm/` to `quivra-llm` package | 10.3.4 | src/metrics/llm/ → packages/quivra-llm/ | Low | Should | not-started | |
| 10.3.6 | Update pyproject.toml to define optional dependencies for ML/LLM | 10.3.2, 10.3.5 | pyproject.toml | Low | Should | not-started | |
| 10.3.7 | Ensure core quivra works without ML/LLM packages installed | 10.3.6 | tests/unit/test_optional_deps.py | Medium | Should | not-started | |
| 10.3.8 | Document installation of optional packages | 10.3.6 | docs/GETTING_STARTED.md | Low | Should | not-started | |

### 10.4 Unify Config Vocabulary

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.4.1 | Design canonical config format (ADR document) | None | docs/ADR/config-vocabulary.md | Medium | Should | not-started | |
| 10.4.2 | Rename `data_sources` → `sources` (keep alias for backward compat) | 10.4.1 | src/quivra/config/models.py | Low | Should | not-started | |
| 10.4.3 | Rename `analysis_tasks` → `validate` (keep alias for backward compat) | 10.4.1 | src/quivra/config/models.py | Low | Should | not-started | |
| 10.4.4 | Rename `default_metrics` → `checks` or `measure` (keep alias) | 10.4.1 | src/quivra/config/models.py | Low | Should | not-started | |
| 10.4.5 | Add `columns:` shorthand for per-column checks | 10.4.1 | src/quivra/config/models.py | Medium | Should | not-started | |
| 10.4.6 | Add `table:` section for aggregate/full-dataset checks | 10.4.1 | src/quivra/config/models.py | Medium | Should | not-started | |
| 10.4.7 | Add `document:` section for non-tabular JSON/document validation | 10.4.1 | src/quivra/config/models.py | Medium | Could | not-started | |
| 10.4.8 | Update migrate-config CLI to handle vocabulary changes | 10.4.2, 10.4.3, 10.4.4 | src/quivra/cli/migrate.py | Medium | Should | not-started | |
| 10.4.9 | Update all example configs to new vocabulary | 10.4.2-10.4.6 | examples/*.yaml | Low | Should | not-started | |

### 10.5 dbt Integration

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.5.1 | **Phase 1:** Implement `quivra export-dbt` CLI command | None | src/quivra/cli/dbt.py | Medium | Could | not-started | |
| 10.5.2 | Export quivra checks to dbt schema.yml format | 10.5.1 | src/quivra/cli/dbt.py | Medium | Could | not-started | |
| 10.5.3 | Map quivra metrics to dbt-utils equivalents where possible | 10.5.1 | src/quivra/cli/dbt.py | Medium | Could | not-started | |
| 10.5.4 | Write tests for dbt export | 10.5.1 | tests/unit/test_dbt_export.py | Medium | Could | not-started | |
| 10.5.5 | **Phase 2:** Add `dbt_model:` source type to read from dbt manifest | 10.5.1 | src/quivra/config/models.py | Medium | Could | not-started | |
| 10.5.6 | Implement dbt manifest.json parser | 10.5.5 | src/quivra/ingest/dbt.py | Medium | Could | not-started | |
| 10.5.7 | Resolve table paths from dbt run artifacts | 10.5.6 | src/quivra/ingest/dbt.py | Medium | Could | not-started | |
| 10.5.8 | **Phase 3:** Add `quivra run --dbt-project` mode | 10.5.5 | src/quivra/cli/main.py | High | Could | not-started | |
| 10.5.9 | Auto-discover and validate all dbt models in project | 10.5.8 | src/quivra/cli/dbt.py | High | Could | not-started | |
| 10.5.10 | Document dbt integration workflow | 10.5.1, 10.5.5, 10.5.8 | docs/DBT_INTEGRATION.md | Low | Could | not-started | |

### 10.6 Repository Cleanup

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.6.1 | Remove `debug_schema_cache.py` from repo root | None | /debug_schema_cache.py | Low | Must | completed | A1 |
| 10.6.2 | Remove `repro_loader.py` from repo root | None | /repro_loader.py | Low | Must | completed | A1 |
| 10.6.3 | Move `docs/PLAN_*.md` files to `docs/archive/plans/` | None | docs/PLAN_*.md | Low | Should | completed | A1 |
| 10.6.4 | Create ADR template and document key architectural decisions | None | docs/ADR/template.md | Medium | Should | completed | A1 |
| 10.6.5 | Fix typo: rename `examples/biews_condig.yaml` → `examples/views_config.yaml` | None | examples/ | Low | Should | completed | A1 |
| 10.6.6 | Review and consolidate duplicate example configs | None | examples/ | Low | Could | not-started | |
| 10.6.7 | Delete `src/quivra/view_strategies.py` deprecated shim module | None | Deprecated re-export wrapper | Low | Must | completed | A1 |
| 10.6.8 | Delete `src/quivra/views/legacy.py` deprecated compat module | None | Duplicate of view_strategies.py | Low | Must | not-started | |
| 10.6.9 | Remove `DEPRECATED_STRATEGIES` dict and deprecation warnings from `views/strategies.py` | 10.1 | Lines 608-627 | Low | Must | not-started | |
| 10.6.10 | Remove `param_schema` deprecated alias from `@register` decorator in `registry.py` | None | Line 241 | Low | Must | not-started | |
| 10.6.11 | Delete or repurpose `cli/migrate.py` (uses DEPRECATED_STRATEGIES) | 10.6.9 | May keep for future migrations | Low | Should | not-started | |
| 10.6.12 | Remove `STRATEGY_ALIASES` if vocabulary is unified (or keep if useful shortcuts) | 10.1, 10.4 | Evaluate if aliases still needed | Low | Should | not-started | |
| 10.6.13 | Audit and update all internal projects using old quivra API | 10.6.7-10.6.12 | User's other repos | Medium | Must | not-started | |

---

## Phase 11: Extensibility & Integration

### 11.1 Extensible Output Targets

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.1.1 | **Design:** Create PLAN_output_plugins.md - plugin architecture for result outputs | None | Follow @register pattern | Medium | Should | not-started | |
| 11.1.2 | Define `OutputTarget` base class/protocol with `write(results, config)` interface | 11.1.1 | src/quivra/output/base.py | Medium | Should | not-started | |
| 11.1.3 | Create `@register_output` decorator for output plugins | 11.1.2 | src/quivra/output/registry.py | Medium | Should | not-started | |
| 11.1.4 | Refactor existing outputs (json, csv, parquet, stdout) as built-in plugins | 11.1.3 | src/quivra/output/ | Medium | Should | not-started | |
| 11.1.5 | Add output plugin discovery from entry points | 11.1.3 | pyproject.toml entry_points | Medium | Could | not-started | |
| 11.1.6 | Document how to create custom output plugins | 11.1.4 | docs/CUSTOM_OUTPUTS.md | Low | Should | not-started | |
| 11.1.7 | **Example plugin:** Webhook output (POST results to URL) | 11.1.4 | examples/custom_outputs/ | Low | Could | not-started | |
| 11.1.8 | **Example plugin:** Slack notification output | 11.1.7 | examples/custom_outputs/ | Low | Could | not-started | |

### 11.2 Workflow Orchestrator Packages

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.2.1 | Ensure clean Python API entry point: `quivra.validate(config_path) -> Results` | None | src/quivra/api.py | Low | Must | not-started | |
| 11.2.2 | **quivra-airflow:** Create separate package with `QuivraValidateOperator` | 11.2.1 | packages/quivra-airflow/ | Medium | Could | not-started | |
| 11.2.3 | **quivra-dagster:** Create separate package with `quivra_resource` and `@quivra_asset` | 11.2.1 | packages/quivra-dagster/ | Medium | Could | not-started | |
| 11.2.4 | **quivra-prefect:** Create separate package with `@task` wrapper | 11.2.1 | packages/quivra-prefect/ | Medium | Could | not-started | |
| 11.2.5 | Document orchestrator integration patterns | 11.2.1 | docs/ORCHESTRATORS.md | Low | Should | not-started | |

### 11.3 Real-World Examples

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.3.1 | **E-commerce:** Order data validation (nulls, price ranges, status enums) | None | examples/real-world/ecommerce/ | Low | Should | not-started | |
| 11.3.2 | **Healthcare:** Patient records with PII detection, date consistency | None | examples/real-world/healthcare/ | Medium | Should | not-started | |
| 11.3.3 | **Finance:** Transaction data with balance checks, currency validation | None | examples/real-world/finance/ | Medium | Should | not-started | |
| 11.3.4 | **IoT/Sensors:** Time-series with gap detection, range validation | None | examples/real-world/iot/ | Medium | Should | not-started | |
| 11.3.5 | **ML Pipeline:** Feature store validation, train/test distribution drift | None | examples/real-world/ml-pipeline/ | Medium | Should | not-started | |
| 11.3.6 | **Data Lake:** Multi-table join quality, referential integrity | None | examples/real-world/data-lake/ | Medium | Should | not-started | |
| 11.3.7 | Add README to each real-world example explaining the scenario | 11.3.1-11.3.6 | examples/real-world/*/README.md | Low | Should | not-started | |

### 11.4 Billion-Row Benchmark

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.4.1 | Research 1BRC challenge format and data characteristics | None | github.com/gunnarmorling/1brc | Low | Should | not-started | |
| 11.4.2 | Generate 1B row test dataset (weather station format or custom) | 11.4.1 | benchmarks/generate_1b_data.py | Medium | Should | not-started | |
| 11.4.3 | Run core metrics suite on 1B rows, document memory and time | 11.4.2 | benchmarks/bench_1b.py | Medium | Should | not-started | |
| 11.4.4 | Profile and optimize any bottlenecks found at 1B scale | 11.4.3 | May need streaming/chunked processing | High | Could | not-started | |
| 11.4.5 | Document 1B benchmark results in RESULTS_1B.md | 11.4.3 | benchmarks/RESULTS_1B.md | Low | Should | not-started | |
| 11.4.6 | Compare against other validation tools at 1B scale if possible | 11.4.5 | Great Expectations, Pandera | Medium | Could | not-started | |

---

## Phase 12: Package Splits (Planning Required)

### 12.1 ML Metrics Package Planning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.1.1 | **Create PLAN_ml_metrics_package.md** - scope, metrics list, dependencies | None | docs/plans/ | Medium | Should | not-started | |
| 12.1.2 | Define which metrics belong in quivra-ml vs core | 12.1.1 | drift, distribution, feature stats | Low | Should | not-started | |
| 12.1.3 | Identify optional dependencies (scikit-learn, scipy, etc.) | 12.1.1 | Keep core dependency-light | Low | Should | not-started | |
| 12.1.4 | Design plugin registration for ML metrics | 12.1.1, 10.3 | Entry points | Medium | Should | not-started | |
| 12.1.5 | Create quivra-ml package skeleton | 12.1.1-12.1.4 | packages/quivra-ml/ | Medium | Should | not-started | |
| 12.1.6 | Migrate relevant metrics to quivra-ml | 12.1.5 | src/metrics/ml/ | Medium | Should | not-started | |
| 12.1.7 | Add tests and docs for quivra-ml | 12.1.6 | packages/quivra-ml/tests/ | Medium | Should | not-started | |

### 12.2 LLM Metrics Package Planning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.2.1 | **Create PLAN_llm_metrics_package.md** - scope, metrics list, LLM providers | None | docs/plans/ | Medium | Should | not-started | |
| 12.2.2 | Define LLM-specific metrics (semantic similarity, embedding drift, hallucination detection) | 12.2.1 | Research existing approaches | Medium | Should | not-started | |
| 12.2.3 | Design provider abstraction (OpenAI, Anthropic, local models) | 12.2.1 | Avoid vendor lock-in | Medium | Should | not-started | |
| 12.2.4 | Identify dependencies (openai, anthropic, sentence-transformers, etc.) | 12.2.1 | Optional heavy deps | Low | Should | not-started | |
| 12.2.5 | Create quivra-llm package skeleton | 12.2.1-12.2.4 | packages/quivra-llm/ | Medium | Could | not-started | |
| 12.2.6 | Implement core LLM metrics | 12.2.5 | packages/quivra-llm/src/ | High | Could | not-started | |
| 12.2.7 | Add tests (with mocked LLM responses) and docs | 12.2.6 | packages/quivra-llm/tests/ | Medium | Could | not-started | |

### 12.3 Stats Metrics Package Planning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.3.1 | **Create PLAN_stats_metrics_package.md** - scope, statistical tests, dependencies | None | docs/plans/ | Medium | Should | not-started | |
| 12.3.2 | Define advanced stats metrics (hypothesis tests, outlier detection, distribution fitting) | 12.3.1 | Beyond basic descriptive stats | Medium | Should | not-started | |
| 12.3.3 | Identify dependencies (scipy, statsmodels, etc.) | 12.3.1 | Heavy scientific deps | Low | Should | not-started | |
| 12.3.4 | Create quivra-stats package skeleton | 12.3.1-12.3.3 | packages/quivra-stats/ | Medium | Should | not-started | |
| 12.3.5 | Migrate advanced statistical metrics from core | 12.3.4 | Keep basic stats in core | Medium | Should | not-started | |
| 12.3.6 | Add tests and docs for quivra-stats | 12.3.5 | packages/quivra-stats/tests/ | Medium | Should | not-started | |

### 12.4 Schema Inference

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.4.1 | **Create PLAN_schema_inference.md** - auto-generate validation rules from sample data | None | docs/plans/ | Medium | Must | not-started | |
| 12.4.2 | Define inference strategies: strict (exact), relaxed (nullable), statistical (ranges) | 12.4.1 | Config options | Medium | Should | not-started | |
| 12.4.3 | Implement column type inference from Polars dtypes | 12.4.1 | src/quivra/infer/types.py | Medium | Should | not-started | |
| 12.4.4 | Implement null percentage inference → completeness thresholds | 12.4.3 | src/quivra/infer/completeness.py | Low | Should | not-started | |
| 12.4.5 | Implement numeric range inference (min/max with padding) | 12.4.3 | src/quivra/infer/ranges.py | Low | Should | not-started | |
| 12.4.6 | Implement string pattern inference (regex from samples) | 12.4.3 | src/quivra/infer/patterns.py | High | Could | not-started | |
| 12.4.7 | Implement enum/categorical inference from unique values | 12.4.3 | src/quivra/infer/enums.py | Medium | Should | not-started | |
| 12.4.8 | Implement uniqueness inference (detect natural keys) | 12.4.3 | src/quivra/infer/uniqueness.py | Medium | Should | not-started | |
| 12.4.9 | Create `quivra infer <source>` CLI command | 12.4.3-12.4.8 | Outputs YAML config | Medium | Should | not-started | |
| 12.4.10 | Add `--strictness` flag (strict/relaxed/statistical) | 12.4.9 | CLI option | Low | Should | not-started | |
| 12.4.11 | Add `--output` flag to write inferred config to file | 12.4.9 | CLI option | Low | Should | not-started | |
| 12.4.12 | Document schema inference workflow | 12.4.9 | docs/SCHEMA_INFERENCE.md | Low | Should | not-started | |
| 12.4.13 | Add example: infer → review → customize workflow | 12.4.12 | examples/infer/ | Low | Should | not-started | |

---

---

## Summary Statistics (Final - Full Coverage)

### By Phase

| Phase | Total Tasks | Must | Should | Could | Won't |
|-------|------------|------|--------|-------|-------|
| **0: Foundation** | 13 | 8 | 4 | 0 | 0 |
| **1: Data Sources** | 29 | 7 | 14 | 8 | 0 |
| **2: Robustness** | 43 | 11 | 32 | 0 | 0 |
| **3: Metrics** | 37 | 4 | 30 | 3 | 0 |
| **4: Views** | 15 | 0 | 15 | 0 | 0 |
| **5: Documentation** | 37 | 2 | 35 | 0 | 0 |
| **6: Testing** | 42 | 6 | 32 | 4 | 0 |
| **7: Performance** | 18 | 0 | 8 | 10 | 0 |
| **8: Release** | 35 | 14 | 21 | 0 | 0 |
| **9: Code Audit** | 30 | 6 | 17 | 7 | 0 |
| **10: API Simplification** | 55 | 8 | 35 | 12 | 0 |
| **11: Extensibility** | 27 | 1 | 17 | 9 | 0 |
| **12: Package Splits** | 40 | 1 | 36 | 3 | 0 |
| **X: Cross-Cutting** | 34 | 3 | 22 | 9 | 0 |
| **TOTAL** | **455** | **71** | **318** | **65** | **0** |

### By Complexity

| Complexity | Count | Estimated Effort |
|-----------|-------|------------------|
| **Low** | 193 | ~193-772 hours (~5-19 weeks @ 40 hrs/wk) |
| **Medium** | 163 | ~652-1304 hours |
| **High** | 24 | ~192+ hours |
| **TOTAL** | **380** | ~1037-2268 hours (~26-57 weeks @ 40 hrs/wk) |

### By Priority

| Priority | Count | Estimated Effort |
|----------|-------|------------------|
| **Must** | 63 | ~17% of roadmap |
| **Should** | 265 | ~69% of roadmap |
| **Could** | 53 | ~14% of roadmap |
| **Won't** | 0 | N/A |

### Effort Estimation (Revised for Full Coverage)

**Solo Developer**:
- Must-Have (55 tasks): ~2-3 weeks
- Should-Have (205 tasks): ~6-9 weeks  
- Could-Have (34 tasks): ~1-2 weeks
- **Total: 9-14 weeks** (extended due to comprehensive coverage)

**Two Developers (Parallel)**:
- Can parallelize by phase, domain, or test/feature split
- Estimated **5-7 weeks** with good coordination

**Three Developers**:
- Full feature/test/doc parallelization possible
- Estimated **3-4 weeks**

### Task Distribution by Complexity

- **45% Low Complexity** (145 tasks): Quick wins, documentation, small refactors
- **43% Medium Complexity** (128 tasks): Core features, moderate refactors, integration
- **7% High Complexity** (22 tasks): Major features, architecture changes, complex tests

### Critical Path Analysis

**Must-Have Blocker Chain** (Core v1.0 features):
1. Phase 0: Foundation (1 week)
2. Phase 1.1-1.2: File formats + remote (1 week)
3. Phase 2: Robustness & validation (1 week)
4. Phase 3.1-3.2: Metric discovery & parameterization (1 week)
5. Phase 8: Release (1 week)
- **Minimum critical path: 5 weeks** (with parallelization of non-blockers)

---

## Legend

- **Complexity**: 
  - Low (~1-4 hours): Minor fixes, simple additions, documentation
  - Medium (~4-8 hours): Feature implementation, moderate refactoring
  - High (~8+ hours): Major features, complex integrations, large refactors

- **Priority**: 
  - Must (blocker): Required for 9.0+ rating, v0.2.0 release blocker
  - Should (important): Improves user experience, polishes product
  - Could (nice-to-have): v1.1 candidates, performance optimizations
  - Won't (out of scope): Non-goals per ROADMAP

- **Status**: 
  - not-started: Ready to begin
  - in-progress: Currently being worked on
  - completed: Finished and verified
  - blocked: Waiting for another task

- **Dependencies**: Task IDs that must complete before this task can begin (critical path)

- **Related Info**: Link to roadmap section, config file, code module, or test file
