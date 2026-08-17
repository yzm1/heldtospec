# Quivra Task Tracker

**Status**: In Progress (v0.2.0 Development)
**Last Updated**: 2026-01-14

**Progress**: 1006/1229 tasks complete (81.9%)

**Release Strategy**:
- **v0.2.0**: Complete all Should/Could tasks → Tag & upload to TestPyPI for validation
- **v0.3.0**: Enhanced extensibility, improved docs, production-ready features
- **v0.4.0**: Breaking changes cleanup, security hardening, enterprise features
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
| 1.5.3 | Document how to write a custom loader plugin | 1.5.2 | docs/PLUGINS.md | Low | Should | completed | A1 |
| 1.6.1 | **Implement JSONL/NDJSON support using Polars `scan_ndjson()`** | 1.5.1 | src/quivra/ingest/jsonl.py | Low | Must | completed | A1 |
| 1.6.2 | Register `.jsonl` and `.ndjson` extensions in loader registry | 1.6.1 | src/quivra/ingest/jsonl.py | Low | Must | completed | A1 |
| 1.6.3 | Write unit tests for JSONL loading (local files) | 1.6.2 | tests/unit/test_ingest_jsonl.py | Medium | Must | completed | A1 |
| 1.6.4 | Write integration test for remote JSONL (S3/HTTP) | 1.6.3 | tests/integration/test_remote_sources.py | Medium | Should | completed | A1 |
| 1.6.5 | Update CONFIG_REFERENCE.md to clarify JSON vs JSONL | 1.6.2 | docs/CONFIG_REFERENCE.md | Low | Must | completed | A1 |
| 1.6.6 | Add JSONL example to examples/ directory | 1.6.2 | examples/data/sample.jsonl | Low | Should | completed | A1 |
| 1.7.1 | **Implement Arrow IPC/Feather support using Polars `scan_ipc()`** | 1.5.1 | src/quivra/ingest/arrow.py | Low | Must | completed | A1 |
| 1.7.2 | Register `.arrow`, `.feather`, `.ipc` extensions | 1.7.1 | src/quivra/ingest/arrow.py | Low | Must | completed | A1 |
| 1.7.3 | Write unit tests for Arrow IPC loading | 1.7.2 | tests/unit/test_ingest_arrow.py | Medium | Must | completed | A1 |
| 1.7.4 | Test remote Arrow IPC files (S3/HTTP) | 1.7.3 | tests/integration/test_remote_sources.py | Low | Should | completed | A1 |
| 1.7.5 | **Implement TSV support using `scan_csv(separator='\\t')`** | 1.5.1 | src/quivra/ingest/tsv.py | Low | Should | completed | A1 |
| 1.7.6 | Register `.tsv` and `.tab` extensions | 1.7.5 | src/quivra/ingest/tsv.py | Low | Should | completed | A1 |
| 1.7.7 | Write unit tests for TSV loading | 1.7.6 | tests/unit/test_ingest_tsv.py | Low | Should | completed | A1 |
| 1.7.8 | Investigate Avro support - check if Polars bundles or needs dependency | 1.5.1 | Research task | Low | Could | completed | |
| 1.7.9 | Implement Avro loader if native Polars support available | 1.7.8 | src/quivra/ingest/avro.py | Medium | Could | completed | |
| 1.7.10 | Document native file format support in README | 1.6.2, 1.7.2, 1.7.6 | README.md | Low | Must | completed | A1 |
| 1.8.1 | **Create `quivra[excel]` optional dependency group** | 12.1.1 | pyproject.toml | Low | Must | completed | A1 |
| 1.8.2 | Add `openpyxl` and `xlrd` to `quivra[excel]` extras | 1.8.1 | pyproject.toml | Low | Must | completed | A1 |
| 1.8.3 | Implement Excel loader using `pl.read_excel()` | 1.8.2 | src/quivra/ingest/excel.py | Medium | Must | completed | A1 |
| 1.8.4 | Register `.xlsx` and `.xls` extensions (requires excel extra) | 1.8.3 | src/quivra/ingest/excel.py | Low | Must | completed | A1 |
| 1.8.5 | Write unit tests for Excel loading (mock Excel files) | 1.8.4 | tests/unit/test_ingest_excel.py | Medium | Must | completed | A1 |
| 1.8.6 | Document Excel support and installation in README | 1.8.4 | README.md, docs/CONFIG_REFERENCE.md | Low | Must | completed | A1 |
| 1.8.7 | **Create `quivra[delta]` optional dependency group** | 12.1.1 | pyproject.toml | Low | Should | completed | |
| 1.8.8 | Add `deltalake` to `quivra[delta]` extras | 1.8.7 | pyproject.toml | Low | Should | completed | |
| 1.8.9 | Implement Delta Lake loader using `pl.read_delta()` or `scan_delta()` | 1.8.8 | src/quivra/ingest/delta.py | High | Should | completed | |
| 1.8.10 | Register Delta Lake path detection (directory-based) | 1.8.9 | src/quivra/ingest/delta.py | Medium | Should | completed | |
| 1.8.11 | Write integration tests for Delta Lake loading | 1.8.10 | tests/integration/test_delta.py | High | Should | completed | |
| 1.8.12 | Document Delta Lake support (time travel, versions) | 1.8.10 | docs/CONFIG_REFERENCE.md | Medium | Should | completed | |
| 1.8.13 | **Create `quivra[iceberg]` optional dependency group** | 12.1.1 | pyproject.toml | Low | Should | completed | |
| 1.8.14 | Add `pyiceberg` to `quivra[iceberg]` extras | 1.8.13 | pyproject.toml | Low | Should | completed | |
| 1.8.15 | Implement Iceberg loader using `pyiceberg` + Polars | 1.8.14 | src/quivra/ingest/iceberg.py | High | Should | completed | |
| 1.8.16 | Write integration tests for Iceberg tables | 1.8.15 | tests/integration/test_iceberg.py | High | Should | completed | |
| 1.8.17 | Document Iceberg support (catalogs, snapshots) | 1.8.15 | docs/CONFIG_REFERENCE.md | Medium | Should | completed | |
| 1.8.18 | Create `quivra[orc]` optional dependency (if requested) | 12.1.1 | pyproject.toml | Low | Could | completed | A3 |
| 1.8.19 | Create `quivra[hudi]` optional dependency (if requested) | 12.1.1 | pyproject.toml | Low | Could | completed | A3 |
| 1.8.20 | Create ADR documenting file format support strategy | 1.8.17 | docs/ADR/0024-file-formats.md | Low | Should | completed | A3 |

### 1.9 YAML Data Format Support

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 1.9.1 | **Implement YAML data loader using PyYAML** | 1.5.1 | src/quivra/ingest/yaml.py | Medium | Should | completed | A1 |
| 1.9.2 | Add PyYAML to core dependencies (already common) | 1.9.1 | pyproject.toml | Low | Should | completed | A1 |
| 1.9.3 | Register `.yaml` and `.yml` extensions in loader registry | 1.9.1 | src/quivra/ingest/yaml.py | Low | Should | completed | A1 |
| 1.9.4 | Support YAML list-of-dicts format (records) | 1.9.1 | Standard tabular format | Low | Should | completed | A1 |
| 1.9.5 | Support nested YAML with path extraction | 1.9.1 | `data_path: "results.items"` | Medium | Should | completed | A1 |
| 1.9.6 | Write unit tests for YAML loading | 1.9.3 | tests/unit/test_ingest_yaml.py | Medium | Should | completed | A1 |
| 1.9.7 | Add YAML example to examples/ directory | 1.9.3 | examples/data/sample.yaml | Low | Should | completed | A1 |
| 1.9.8 | Document YAML format support in CONFIG_REFERENCE | 1.9.3 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A1 |

### 1.10 XML Data Format Support

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 1.10.1 | **Implement XML data loader using lxml/ElementTree** | 1.5.1 | src/quivra/ingest/xml.py | Medium | Could | completed | A1 |
| 1.10.2 | Create `quivra[xml]` optional dependency group | 1.10.1 | pyproject.toml | Low | Could | completed | A1 |
| 1.10.3 | Register `.xml` extension in loader registry | 1.10.1 | src/quivra/ingest/xml.py | Low | Could | completed | A1 |
| 1.10.4 | Support XPath-based record extraction | 1.10.1 | `xpath: "//record"` config | High | Could | completed | A1 |
| 1.10.5 | Write unit tests for XML loading | 1.10.3 | tests/unit/test_ingest_xml.py | Medium | Could | completed | A1 |
| 1.10.6 | Document XML format support | 1.10.3 | docs/CONFIG_REFERENCE.md | Low | Could | completed | |

### 1.11 SQLite File Database Support

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 1.11.1 | **Implement SQLite loader using connectorx (preferred) or sqlite3** | 1.5.1 | src/quivra/ingest/sqlite.py | Medium | Should | completed | A1 |
| 1.11.2 | Register `.db`, `.sqlite`, `.sqlite3` extensions | 1.11.1 | src/quivra/ingest/sqlite.py | Low | Should | completed | A1 |
| 1.11.3 | Support `query` config option for custom SQL | 1.11.1 | SELECT statement support | Medium | Should | completed | A1 |
| 1.11.4 | Support `table` config option for direct table read | 1.11.1 | Simple table name | Low | Should | completed | A1 |
| 1.11.5 | Write unit tests for SQLite loading | 1.11.2 | tests/unit/test_ingest_sqlite.py | Medium | Should | completed | A1 |
| 1.11.6 | Test SQLite with multiple tables | 1.11.4 | Multi-view configs | Low | Should | completed | A1 |
| 1.11.7 | Document SQLite file database support | 1.11.2 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A1 |

### 1.12 TOML Data Format Support

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 1.12.1 | **Implement TOML data loader using tomllib (3.11+)** | 1.5.1 | src/quivra/ingest/toml.py | Low | Could | completed | A1 |
| 1.12.2 | Register `.toml` extension in loader registry | 1.12.1 | src/quivra/ingest/toml.py | Low | Could | completed | A1 |
| 1.12.3 | Support nested TOML with path extraction | 1.12.1 | `data_path: "servers"` | Medium | Could | completed | A1 |
| 1.12.4 | Write unit tests for TOML loading | 1.12.2 | tests/unit/test_ingest_toml.py | Low | Could | completed | A1 |
| 1.12.5 | Document TOML format support | 1.12.2 | docs/CONFIG_REFERENCE.md | Low | Could | completed | A1 |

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

### 6.5 Known Issues & Regressions

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 6.5.1 | Fix XML ingestion test failure (shape mismatch) | None | tests/unit/test_ingest_xml.py | Medium | Must | completed | A1 |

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
| 8.5.1 | Create `tox.ini` for multi-version testing (py310-py314) | 8.2.1 | tox.ini | Low | Should | completed | A1 |
| 8.5.2 | Add `tox` to dev dependencies in pyproject.toml | 8.5.1 | pyproject.toml | Low | Should | completed | A1 |
| 8.5.3 | Configure tox `extras = dev` to use existing pytest setup | 8.5.1 | tox.ini | Low | Should | completed | A1 |
| 8.5.4 | Add tox `smoke-testpypi` environment for install verification | 8.5.1, 8.3.5 | tox.ini | Low | Should | completed | A3 |
| 8.5.5 | Run tox locally to verify tests pass on py310-py314 | 8.5.3 | Local testing | Medium | Should | blocked | A3 |
| 8.5.6 | Document tox usage in CONTRIBUTING.md | 8.5.1 | CONTRIBUTING.md | Low | Should | completed | A3 |
| 8.5.7 | Add Python 3.13, 3.14 classifiers to pyproject.toml | 8.2.1 | pyproject.toml | Low | Must | completed | |
| 8.5.8 | Create TestPyPI smoke test script (per-version install check) | 8.3.5 | scripts/smoke_testpypi.sh | Low | Could | completed | A1 |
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
| 5.1.13 | Update README and user-facing docs, ensure cross-linking | 5.1.1 | README.md, docs/ | Low | Must | completed | A2 |
| 5.1.14 | Ensure credit to Yali Zak-Malkin in docs | None | README.md, docs/ | Low | Must | completed | A2 |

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
| 9.3.4 | **Bug:** Fix `tests/metrics/test_metrics_stats.py` import errors (OutlierCount class vs outlier_count func) | None | tests/metrics/test_metrics_stats.py | Low | Must | completed | A1 |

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
| 9.6.4 | Remove `views/legacy.py` after deprecation period (v1.0 or later) | None | src/quivra/views/legacy.py | Low | Could | completed | A1 |
| 9.6.5 | **Library-First:** Move `profile/renderer.py` → `cli/profile_renderer.py` | None | Rich dependency in library | Low | Must | completed | A1 |
| 9.6.6 | **Library-First:** Move `diff/renderer.py` → `cli/diff_renderer.py` | 9.6.5 | Rich dependency in library | Low | Must | completed | A1 |
| 9.6.7 | Update CLI commands to import from new renderer locations | 9.6.6 | src/quivra/cli/ | Low | Must | completed | A1 |
| 9.6.8 | Remove empty renderer.py stubs or add deprecation shim | 9.6.7 | Backwards compatibility | Low | Should | completed | A1 |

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
| 10.1.5 | Update all example configs to use new `scope:` vocabulary | 10.1.2 | examples/*.yaml | Low | Should | completed | A1 |
| 10.1.6 | Update documentation with new `scope:` terminology | 10.1.5 | docs/CONFIG_REFERENCE.md, docs/GETTING_STARTED.md | Low | Should | completed | A1 |

### 10.2 Add `expr:` Check for Inline Polars Expressions

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.2.1 | Implement `expr_check` metric using `pl.sql_expr()` | None | src/metrics/validity_checks.py | Medium | Should | completed | A1 |
| 10.2.2 | Support boolean expressions (all rows must match) | 10.2.1 | src/metrics/validity_checks.py | Medium | Should | completed | A1 |
| 10.2.3 | Support scalar expressions (return computed value) | 10.2.1 | src/metrics/validity_checks.py | Medium | Should | completed | A1 |
| 10.2.4 | Add `expr:` shorthand syntax in YAML config | 10.2.1 | src/quivra/config/models.py | Medium | Should | completed | A1 |
| 10.2.5 | Add security documentation for `expr:` (same model as `row_query`) | 10.2.1 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A1 |
| 10.2.6 | Write tests for expr_check with various expression types | 10.2.1 | tests/unit/test_expr_check.py | Medium | Should | completed | A1 |
| 10.2.7 | Add examples showing common expr patterns | 10.2.1 | examples/ex_expr_checks.yaml | Low | Should | completed | A1 |

### 10.3 Split LLM/ML/Stats into Optional Packages

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.3.1 | Create `quivra-ml` package structure with linreg_r2, pearson_r, sklearn checks | None | packages/quivra-ml/ | Medium | Should | completed | A1 |
| 10.3.2 | Move `src/metrics/ml/` to `quivra-ml` package | 10.3.1 | src/metrics/ml/ → packages/quivra-ml/ | Low | Should | completed | A1 |
| 10.3.3 | Move `src/metrics/pearson_r.py`, `linreg_r2.py` to `quivra-ml` | 10.3.1 | src/metrics/ | Low | Should | completed | A1 |
| 10.3.4 | Create `quivra-llm` package structure | None | packages/quivra-llm/ | Medium | Should | completed | A1 |
| 10.3.5 | Move `src/metrics/llm/` to `quivra-llm` package | 10.3.4 | src/metrics/llm/ → packages/quivra-llm/ | Low | Should | completed | A1 |
| 10.3.6 | Update pyproject.toml to define optional dependencies for ML/LLM | 10.3.2, 10.3.5 | pyproject.toml | Low | Should | completed | A1 |
| 10.3.7 | Ensure core quivra works without ML/LLM packages installed | 10.3.6 | tests/unit/test_optional_deps.py | Medium | Should | completed | A1 |
| 10.3.8 | Document installation of optional packages | 10.3.6 | docs/GETTING_STARTED.md | Low | Should | completed | A1 |

### 10.4 Unify Config Vocabulary

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.4.1 | Design canonical config format (ADR document) | None | docs/ADR/config-vocabulary.md | Medium | Should | completed | A1 |
| 10.4.2 | Rename `data_sources` → `sources` (keep alias for backward compat) | 10.4.1 | src/quivra/config/models.py | Low | Should | completed | A1 |
| 10.4.3 | Rename `analysis_tasks` → `validate` (keep alias for backward compat) | 10.4.1 | src/quivra/config/models.py | Low | Should | completed | A1 |
| 10.4.4 | Rename `default_metrics` → `checks` or `measure` (keep alias) | 10.4.1 | src/quivra/config/models.py | Low | Should | completed | A1 |
| 10.4.5 | Add `columns:` shorthand for per-column checks | 10.4.1 | src/quivra/config/models.py | Medium | Should | completed | A1 |
| 10.4.6 | Add `table:` section for aggregate/full-dataset checks | 10.4.1 | src/quivra/config/models.py | Medium | Should | completed | A1 |
| 10.4.7 | Document JSON/YAML/TOML as first-class sources: add examples showing nested data extraction, cross-format joins (CSV+JSON), clarify all metrics work on all formats | 10.4.1 | docs/CONFIG_REFERENCE.md, examples/ | Medium | Should | completed | A1 |
| 10.4.8 | Update migrate-config CLI to handle vocabulary changes | 10.4.2, 10.4.3, 10.4.4 | src/quivra/cli/migrate.py | Medium | Should | completed | A1 |
| 10.4.9 | Update all example configs to new vocabulary | 10.4.2-10.4.6 | examples/*.yaml | Low | Should | completed | A1 |

### 10.5 dbt Integration

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 10.5.1 | **Phase 1:** Implement `quivra export-dbt` CLI command | None | src/quivra/cli/dbt.py | Medium | Could | completed | A1 |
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
| 10.6.6 | Review and consolidate duplicate example configs | None | examples/ | Low | Could | completed | A1 |
| 10.6.7 | Delete `src/quivra/view_strategies.py` deprecated shim module | None | Deprecated re-export wrapper | Low | Must | completed | A1 |
| 10.6.8 | Delete `src/quivra/views/legacy.py` deprecated compat module | None | Duplicate of view_strategies.py | Low | Must | completed | A1 |
| 10.6.9 | Remove `DEPRECATED_STRATEGIES` dict and deprecation warnings from `views/strategies.py` | 10.1 | Lines 608-627 | Low | Must | completed | A1 |
| 10.6.10 | Remove `param_schema` deprecated alias from `@register` decorator in `registry.py` | None | Line 241 | Low | Must | completed | A1 |
| 10.6.11 | Delete or repurpose `cli/migrate.py` (uses DEPRECATED_STRATEGIES) | 10.6.9 | May keep for future migrations | Low | Should | completed | A1 |
| 10.6.12 | Remove `STRATEGY_ALIASES` if vocabulary is unified (or keep if useful shortcuts) | 10.1, 10.4 | Evaluate if aliases still needed | Low | Should | completed | A1 |
| 10.6.13 | Audit and update all internal projects using old quivra API | 10.6.7-10.6.12 | User's other repos | Medium | Must | not-started | |

---

## Phase 11: Extensibility & Integration

### 11.1 Extensible Output Targets

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.1.1 | **Design:** Create PLAN_output_plugins.md - plugin architecture for result outputs | None | Follow @register pattern | Medium | Should | completed | A1 |
| 11.1.2 | Define `OutputTarget` base class/protocol with `write(results, config)` interface | 11.1.1 | src/quivra/output/base.py | Medium | Should | completed | A1 |
| 11.1.3 | Create `@register_output` decorator for output plugins | 11.1.2 | src/quivra/output/registry.py | Medium | Should | completed | A1 |
| 11.1.4 | Refactor existing outputs (json, csv, parquet, stdout) as built-in plugins | 11.1.3 | src/quivra/output/ | Medium | Should | completed | A1 |
| 11.1.5 | Add output plugin discovery from entry points | 11.1.3 | pyproject.toml entry_points | Medium | Could | completed | A1 |
| 11.1.6 | Document how to create custom output plugins | 11.1.4 | docs/CUSTOM_OUTPUTS.md | Low | Should | completed | A1 |
| 11.1.7 | **Example plugin:** Webhook output (POST results to URL) | 11.1.4 | examples/custom_outputs/ | Low | Could | completed | A1 |
| 11.1.8 | **Example plugin:** Slack notification output | 11.1.7 | examples/custom_outputs/ | Low | Could | completed | A1 |
| 11.1.9 | **Implement SQL output plugin:** Insert validation results into a database table | 11.1.4 | src/quivra/output/sql.py | High | Could | not-started | |
| 11.1.10 | **Implement JUnit XML output plugin:** Export results for CI/CD integration | 11.1.4 | src/quivra/output/junit.py | Medium | Should | completed | A1 |

### 11.2 Workflow Orchestrator Packages

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.2.1 | Ensure clean Python API entry point: `quivra.validate(config_path) -> Results` | None | src/quivra/api.py | Low | Must | completed | A1 |
| 11.2.2 | **quivra-airflow:** Create separate package with `QuivraValidateOperator` | 11.2.1 | packages/quivra-airflow/ | Medium | Could | not-started | |
| 11.2.3 | **quivra-dagster:** Create separate package with `quivra_resource` and `@quivra_asset` | 11.2.1 | packages/quivra-dagster/ | Medium | Could | not-started | |
| 11.2.4 | **quivra-prefect:** Create separate package with `@task` wrapper | 11.2.1 | packages/quivra-prefect/ | Medium | Could | not-started | |
| 11.2.5 | Document orchestrator integration patterns | 11.2.1 | docs/ORCHESTRATORS.md | Low | Should | completed | A2 |

### 11.3 Real-World Examples

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.3.1 | **E-commerce:** Order data validation (nulls, price ranges, status enums) | None | examples/real-world/ecommerce/ | Low | Should | completed | A1 |
| 11.3.2 | **Healthcare:** Patient records with PII detection, date consistency | None | examples/real-world/healthcare/ | Medium | Should | completed | A1 |
| 11.3.3 | **Finance:** Transaction data with balance checks, currency validation | None | examples/real-world/finance/ | Medium | Should | completed | A1 |
| 11.3.4 | **IoT/Sensors:** Time-series with gap detection, range validation | None | examples/real-world/iot/ | Medium | Should | completed | A1 |
| 11.3.5 | **ML Pipeline:** Feature store validation, train/test distribution drift | None | examples/real-world/ml-pipeline/ | Medium | Should | completed | A1 |
| 11.3.6 | **Data Lake:** Multi-table join quality, referential integrity | None | examples/real-world/data-lake/ | Medium | Should | completed | A1 |
| 11.3.7 | Add README to each real-world example explaining the scenario | 11.3.1-11.3.6 | examples/real-world/*/README.md | Low | Should | completed | A1 |

### 11.4 Billion-Row Benchmark

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.4.1 | Research 1BRC challenge format and data characteristics | None | github.com/gunnarmorling/1brc | Low | Should | completed | A1 |
| 11.4.2 | Generate 1B row test dataset (weather station format or custom) | 11.4.1 | benchmarks/generate_1b_data.py | Medium | Should | completed | A1 |
| 11.4.3 | Run core metrics suite on 1B rows, document memory and time | 11.4.2 | benchmarks/bench_1b.py | Medium | Should | completed | A1 |
| 11.4.4 | Profile and optimize any bottlenecks found at 1B scale | 11.4.3 | May need streaming/chunked processing | High | Could | not-started | |
| 11.4.5 | Document 1B benchmark results in RESULTS_1B.md | 11.4.3 | benchmarks/RESULTS_1B.md | Low | Should | completed | A1 |
| 11.4.6 | Compare against other validation tools at 1B scale if possible | 11.4.5 | Great Expectations, Pandera | Medium | Could | not-started | |

### 11.5 Extensible Data Sources

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.5.1 | Define `DataSourcePlugin` protocol/base class | None | src/quivra/ingest/base.py | Medium | Should | completed | A1 |
| 11.5.2 | Create `@register_source` decorator | 11.5.1 | src/quivra/ingest/registry.py | Low | Should | completed | A1 |
| 11.5.3 | Refactor `FileSource` and `DatabaseSource` to use plugin system | 11.5.2 | src/quivra/ingest/ | Medium | Should | completed | A1 |
| 11.5.4 | Update `load_source` to dispatch to registered plugins | 11.5.3 | src/quivra/ingest/core.py | Medium | Should | completed | A1 |
| 11.5.5 | **Example:** REST API Source Plugin | 11.5.4 | examples/custom_sources/api.py | Medium | Could | completed | A1 |
| 11.5.6 | **Example:** S3/GCS Source Plugin (using fsspec) | 11.5.4 | examples/custom_sources/cloud.py | Medium | Could | ✅ | A1 |

### 11.6 Extensible Scopes (View Strategies)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.6.1 | Expose `ViewStrategy` registry via public API | 10.1 | src/quivra/views/registry.py | Low | Should | completed | A2 |
| 11.6.2 | Create `@register_scope` decorator | 11.6.1 | src/quivra/api.py | Low | Should | completed | A2 |
| 11.6.3 | Document how to implement custom scopes | 11.6.2 | docs/CUSTOM_SCOPES.md | Low | Should | completed | A2 |
| 11.6.4 | **Example:** Geospatial Bounding Box Scope | 11.6.3 | examples/custom_scopes/geo.py | Medium | Could | in-progress | A1 |
| 11.6.5 | **Example:** Time-Window Scope (rolling windows) | 11.6.3 | examples/custom_scopes/time.py | Medium | Could | not-started | |

### 11.7 Extensible Secrets & Config Providers

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.7.1 | Refactor `substitute_env_vars` to use a provider registry | None | src/quivra/config/utils.py | Medium | Should | completed | A2 |
| 11.7.2 | Define `ConfigProvider` protocol (e.g. `get(key) -> str`) | 11.7.1 | src/quivra/config/providers.py | Low | Should | completed | A2 |
| 11.7.3 | Implement `EnvVarProvider` (default) | 11.7.2 | src/quivra/config/providers.py | Low | Should | completed | A2 |
| 11.7.4 | **Example:** HashiCorp Vault Provider | 11.7.3 | examples/custom_providers/vault.py | Medium | Could | in-progress | A1 |
| 11.7.5 | **Example:** AWS Secrets Manager Provider | 11.7.3 | examples/custom_providers/aws.py | Medium | Could | not-started | |

### 11.8 Extensible Validators (Conditions)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 11.8.1 | Define `Validator` protocol for checking metric results | None | src/quivra/validation/base.py | Medium | Should | completed | A2 |
| 11.8.2 | Create `@register_validator` decorator | 11.8.1 | src/quivra/validation/registry.py | Low | Should | completed | A2 |
| 11.8.3 | Refactor `ThresholdRule` (min/max/eq) as standard validators | 11.8.2 | src/quivra/validation/builtin_validators.py | Medium | Should | completed | A2 |
| 11.8.4 | Update `AnalysisTask` to accept list of validators | 11.8.3 | src/quivra/config/models.py | High | Should | completed | A2 |
| 11.8.5 | **Example:** Relative Change Validator (vs previous run) | 11.8.4 | examples/custom_validators/drift.py | Medium | Could | ✅ | A1 |
| 11.8.6 | **Example:** Statistical Test Validator (p-value check) | 11.8.4 | examples/custom_validators/stats.py | Medium | Could | not-started | |

---

## Phase 12: Package Splits (Planning Required)

### 12.1 ML Metrics Package Planning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.1.1 | **Create PLAN_ml_metrics_package.md** - scope, metrics list, dependencies | None | docs/plans/ | Medium | Should | completed | A1 |
| 12.1.2 | Define which metrics belong in quivra-ml vs core | 12.1.1 | drift, distribution, feature stats | Low | Should | completed | A2 |
| 12.1.3 | Identify optional dependencies (scikit-learn, scipy, etc.) | 12.1.1 | Keep core dependency-light | Low | Should | completed | A2 |
| 12.1.4 | Design plugin registration for ML metrics | 12.1.1, 10.3 | Entry points | Medium | Should | completed | A1 |
| 12.1.5 | Create quivra-ml package skeleton | 12.1.1-12.1.4 | packages/quivra-ml/ | Medium | Should | completed | A1 |
| 12.1.6 | Migrate relevant metrics to quivra-ml | 12.1.5 | src/metrics/ml/ | Medium | Should | completed | A1 |
| 12.1.7 | Add tests and docs for quivra-ml | 12.1.6 | packages/quivra-ml/tests/ | Medium | Should | completed | A1 |

### 12.2 LLM Metrics Package Planning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.2.1 | **Create PLAN_llm_metrics_package.md** - scope, metrics list, LLM providers | None | docs/plans/ | Medium | Should | completed | A1 |
| 12.2.2 | Define LLM-specific metrics (semantic similarity, embedding drift, hallucination detection) | 12.2.1 | Research existing approaches | Medium | Should | completed | A1 |
| 12.2.3 | Design provider abstraction (OpenAI, Anthropic, local models) | 12.2.1 | Avoid vendor lock-in | Medium | Should | completed | A1 |
| 12.2.4 | Identify dependencies (openai, anthropic, sentence-transformers, etc.) | 12.2.1 | Optional heavy deps | Low | Should | completed | A1 |
| 12.2.5 | Create quivra-llm package skeleton | 12.2.1-12.2.4 | packages/quivra-llm/ | Medium | Could | completed | A1 |
| 12.2.6 | Implement core LLM metrics | 12.2.5 | packages/quivra-llm/src/ | High | Could | completed | A1 |
| 12.2.7 | Add tests (with mocked LLM responses) and docs | 12.2.6 | packages/quivra-llm/tests/ | Medium | Could | completed | A1 |

### 12.3 Stats Metrics Package Planning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.3.1 | **Create PLAN_stats_metrics_package.md** - scope, statistical tests, dependencies | None | docs/plans/ | Medium | Should | completed | A1 |
| 12.3.2 | Define advanced stats metrics (hypothesis tests, outlier detection, distribution fitting) | 12.3.1 | Beyond basic descriptive stats | Medium | Should | completed | A1 |
| 12.3.3 | Identify dependencies (scipy, statsmodels, etc.) | 12.3.1 | Heavy scientific deps | Low | Should | completed | A1 |
| 12.3.4 | Create quivra-stats package skeleton | 12.3.1-12.3.3 | packages/quivra-stats/ | Medium | Should | completed | A1 |
| 12.3.5 | Migrate advanced statistical metrics from core | 12.3.4 | Keep basic stats in core | Medium | Should | completed | A1 |
| 12.3.6 | Add tests and docs for quivra-stats | 12.3.5 | packages/quivra-stats/tests/ | Medium | Should | completed | A1 |

### 12.4 Schema Inference

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 12.4.1 | **Create PLAN_schema_inference.md** - auto-generate validation rules from sample data | None | docs/plans/ | Medium | Must | completed | A1 |
| 12.4.2 | Define inference strategies: strict (exact), relaxed (nullable), statistical (ranges) | 12.4.1 | Config options | Medium | Should | completed | A2 |
| 12.4.3 | Implement column type inference from Polars dtypes | 12.4.1 | src/quivra/infer/types.py | Medium | Should | completed | A2 |
| 12.4.4 | Implement null percentage inference → completeness thresholds | 12.4.3 | src/quivra/infer/completeness.py | Low | Should | completed | A2 |
| 12.4.5 | Implement numeric range inference (min/max with padding) | 12.4.3 | src/quivra/infer/ranges.py | Low | Should | completed | A2 |
| 12.4.6 | Implement string pattern inference (regex from samples) | 12.4.3 | src/quivra/infer/patterns.py | High | Could | not-started | |
| 12.4.7 | Implement enum/categorical inference from unique values | 12.4.3 | src/quivra/infer/enums.py | Medium | Should | completed | A2 |
| 12.4.8 | Implement uniqueness inference (detect natural keys) | 12.4.3 | src/quivra/infer/uniqueness.py | Medium | Should | completed | A2 |
| 12.4.9 | Create `quivra infer <source>` CLI command | 12.4.3-12.4.8 | Outputs YAML config | Medium | Should | completed | A2 |
| 12.4.10 | Add `--strictness` flag (strict/relaxed/statistical) | 12.4.9 | CLI option | Low | Should | completed | A2 |
| 12.4.11 | Add `--output` flag to write inferred config to file | 12.4.9 | CLI option | Low | Should | completed | A2 |
| 12.4.12 | Document schema inference workflow | 12.4.9 | docs/SCHEMA_INFERENCE.md | Low | Should | completed | A2 |
| 12.4.13 | Add example: infer → review → customize workflow | 12.4.12 | examples/infer/ | Low | Should | completed | A2 |

---

## Phase 13: Cross-Table Validation

> **Design Docs:** 
> - [PLAN_cross_table_option_h.md](plans/PLAN_cross_table_option_h.md) - Task-level references (recommended first)
> - [PLAN_cross_table_option_i.md](plans/PLAN_cross_table_option_i.md) - Global relationships block

### 13.0 Architecture Foundation (Option H: Task-Level References)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 13.0.1 | ✅ **Create PLAN_cross_table_option_h.md** - task-level references design | None | docs/plans/PLAN_cross_table_option_h.md | Medium | Must | done | A1 |
| 13.0.2 | ✅ **Create PLAN_cross_table_option_i.md** - global relationships design | None | docs/plans/PLAN_cross_table_option_i.md | Medium | Must | done | A1 |
| 13.0.3 | Add `references: dict[str, str]` field to `AnalysisTask` model | 13.0.1 | src/quivra/config/models.py | Low | Must | completed | A1 |
| 13.0.4 | Add validation: references point to valid data_sources | 13.0.3 | src/quivra/config/validation.py | Low | Must | completed | A1 |
| 13.0.5 | Update evaluator to build references dict from task config | 13.0.4 | src/quivra/evaluator.py | Medium | Must | completed | A1 |
| 13.0.6 | Update evaluator to detect `references` param in metrics and inject | 13.0.5 | inspect.signature | Medium | Must | completed | A1 |
| 13.0.7 | Add JSON Schema generation for `references` field | 13.0.3 | IDE autocomplete | Low | Should | completed | A1 |
| 13.0.8 | Add "did you mean" suggestions for typos in references | 13.0.4 | difflib.get_close_matches | Low | Should | completed | A1 |
| 13.0.9 | Document references syntax in CONFIG_REFERENCE.md | 13.0.6 | docs/CONFIG_REFERENCE.md | Low | Must | completed | A1 |

### 13.1 Referential Integrity Metrics

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 13.1.1 | Implement `referential_integrity` metric - FK exists in parent table | 13.0.6 | src/metrics/cross_table.py | Medium | Must | completed | A1 |
| 13.1.2 | Implement `orphan_count` metric - count rows that fail to join | 13.1.1 | Anti-join based | Low | Should | completed | A1 |
| 13.1.3 | Implement `orphan_rows` metric - return first N orphan rows | 13.1.2 | Debugging aid, sample_size param | Low | Should | completed | A1 |
| 13.1.4 | Implement `lookup_coverage` metric - % of parent values used | 13.1.1 | Reverse of orphan | Low | Should | completed | A1 |
| 13.1.5 | Implement `foreign_key_null_rate` metric - % of FK column that is null | 13.0.6 | Optional FK validation | Low | Could | completed | A1 |
| 13.1.6 | Add integration test: star schema with 5 dimension tables | 13.1.1 | tests/integration/test_star_schema.py | Medium | Must | completed | A1 |
| 13.1.7 | Add example: data-lake multi-table validation | 13.1.1 | examples/cross-table/ | Low | Should | completed | A1 |

### 13.2 Join Cardinality

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 13.2.1 | Implement `join_cardinality` metric - detect 1:1, 1:N, N:1, N:M | 13.0.6 | src/metrics/cross_table.py | Medium | Should | completed | A2 |
| 13.2.2 | Implement `cardinality_match` metric - verify matches expected | 13.2.1 | `expected: one_to_many` param | Low | Should | completed | A2 |
| 13.2.3 | Implement `cardinality_violations` metric - which keys break expectation | 13.2.2 | Returns violating keys | Medium | Could | completed | A2 |
| 13.2.4 | Add unit tests for cardinality detection | 13.2.1 | tests/metrics/test_cardinality.py | Low | Should | completed | A2 |

### 13.3 Cross-Table Uniqueness

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 13.3.1 | Implement `composite_key_unique` for joined data | None | src/metrics/cross_table.py | Medium | Should | completed | A1 |
| 13.3.2 | Support multi-column key specification | 13.3.1 | `key: [source, id]` | Low | Should | completed | A1 |

### 13.4 Cross-Table Consistency (Advanced)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 13.4.1 | Implement `aggregate_match` metric - SUM(child) = parent.total | 13.0.6 | Balance reconciliation | High | Could | not-started | |
| 13.4.2 | Implement `date_ordering_cross` - child.date >= parent.created | 13.0.6 | Temporal consistency | Medium | Could | not-started | |
| 13.4.3 | Implement `hierarchy_valid` - all levels of hierarchy valid | 13.1.1 | Self-referential FK | High | Could | not-started | |

### 13.5 Global Relationships (Option I - Future)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 13.5.1 | Add `Relationship` and `RelationshipEndpoint` Pydantic models | 13.0.9 | src/quivra/config/models.py | Medium | Could | not-started | |
| 13.5.2 | Add `relationships: list[Relationship]` to RootConfig | 13.5.1 | Global relationship block | Low | Could | not-started | |
| 13.5.3 | Implement `RelationshipRegistry` class | 13.5.2 | src/quivra/relationships.py | Medium | Could | not-started | |
| 13.5.4 | Update evaluator to build RelationshipRegistry | 13.5.3 | src/quivra/evaluator.py | Medium | Could | not-started | |
| 13.5.5 | Implement `all_relationships_valid` metric | 13.5.4 | Validates all FKs at once | Medium | Could | not-started | |
| 13.5.6 | Implement `quivra relationship list` CLI command | 13.5.3 | List all relationships | Low | Could | not-started | |
| 13.5.7 | Implement `quivra relationship diagram` - Mermaid/DOT output | 13.5.3 | ERD visualization | Medium | Could | not-started | |
| 13.5.8 | Integrate relationships with lineage graph builder | 13.5.3, 16.4.3 | Auto-add edges | Medium | Could | not-started | |
| 13.5.9 | Document global relationships in CONFIG_REFERENCE.md | 13.5.2 | docs/CONFIG_REFERENCE.md | Low | Could | not-started | |

---

## Phase 14: Core Metrics Expansion

### 14.1 Column-Level Metrics

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 14.1.1 | Implement `value_range` - parameterized min/max check | None | src/metrics/validity_checks.py | Low | Must | completed | A1 |
| 14.1.2 | Implement `allowed_values` - enum/whitelist validation | None | src/metrics/validity_checks.py | Low | Must | completed | A1 |
| 14.1.3 | Implement `forbidden_values` - blacklist validation | None | src/metrics/validity_checks.py | Low | Should | completed | A1 |
| 14.1.4 | Implement `monotonic_check` - always increasing/decreasing | None | src/metrics/validity_checks.py | Medium | Should | completed | A1 |
| 14.1.5 | Implement `string_length_range` - min/max string length | None | src/metrics/validity_checks.py | Low | Should | completed | A1 |
| 14.1.6 | Implement `leading_trailing_whitespace` - detect untrimmed strings | None | src/metrics/validity_checks.py | Low | Should | completed | A1 |
| 14.1.7 | Implement `numeric_precision` - decimal places check | None | src/metrics/validity_checks.py | Medium | Could | completed | A2 |
| 14.1.8 | Implement `date_format_consistency` - all dates same format | None | src/metrics/validity_checks.py | Medium | Should | completed | A2 |
| 14.1.9 | Implement `future_date_check` - dates not in the future | None | src/metrics/validity_checks.py | Low | Should | completed | A1 |
| 14.1.10 | Implement `business_hours_check` - timestamps in expected range | None | src/metrics/temporal.py | Medium | Could | completed | A1 |

### 14.2 Table-Level Metrics

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 14.2.1 | Implement `schema_match` - columns match expected schema exactly | None | src/metrics/table_checks.py | Medium | Must | completed | A1 |
| 14.2.2 | Implement `column_order_check` - columns in expected order | None | src/metrics/table_checks.py | Low | Could | completed | A1 |
| 14.2.3 | Implement `no_extra_columns` - no unexpected columns | None | src/metrics/table_checks.py | Low | Should | completed | A1 |
| 14.2.4 | Implement `primary_key_valid` - composite PK unique and non-null | None | src/metrics/table_checks.py | Medium | Must | completed | A1 |
| 14.2.5 | Implement `row_count_range` - expected row count bounds | None | src/metrics/table_checks.py | Low | Must | completed | A1 |
| 14.2.6 | Implement `freshness_check` - max timestamp within window | None | src/metrics/table_checks.py | Medium | Must | completed | A1 |
| 14.2.7 | Implement `partition_balance` - groups roughly equal sized | None | src/metrics/table_checks.py | Medium | Should | completed | A2 |

### 14.3 Temporal/Time-Series Metrics

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 14.3.1 | Implement `gap_detection` - find missing time intervals | None | src/metrics/temporal.py | Medium | Should | completed | A2 |
| 14.3.2 | Implement `duplicate_timestamps` - same timestamp appears twice | None | src/metrics/temporal.py | Low | Should | completed | A1 |
| 14.3.3 | Implement `sequence_gaps` - missing sequence numbers | None | src/metrics/temporal.py | Medium | Should | completed | A1 |
| 14.3.4 | Implement `late_arriving_data` - data after expected cutoff | None | src/metrics/temporal.py | Medium | Could | completed | A1 |
| 14.3.5 | Implement `timestamp_ordering` - logical ordering (created <= updated) | None | src/metrics/temporal.py | Low | Should | completed | A1 |

### 14.4 Statistical Metrics (Core)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 14.4.1 | Implement `outlier_count` - IQR or z-score based | None | src/metrics/stats.py | Medium | Should | completed | A1 |
| 14.4.2 | Implement `zero_variance_check` - column has only one value | None | src/metrics/stats.py | Low | Should | completed | A1 |
| 14.4.3 | Implement `percentile_bounds` - P95/P99 within range | None | src/metrics/stats.py | Medium | Should | completed | A1 |
| 14.4.4 | Implement `correlation_bounds` - two columns within expected correlation | None | src/metrics/stats.py | Medium | Could | completed | A1 |

### 14.5 Text/String Metrics

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 14.5.1 | Implement `email_format` - valid email structure | None | src/metrics/string_checks.py | Low | Should | completed | A1 |
| 14.5.2 | Implement `url_format` - valid URL structure | None | src/metrics/string_checks.py | Low | Should | completed | A1 |
| 14.5.3 | Implement `phone_format` - valid phone number (parameterized by country) | None | src/metrics/string_checks.py | Medium | Could | completed | A1 |
| 14.5.4 | Implement `uuid_format` - valid UUID v4 | None | src/metrics/string_checks.py | Low | Should | completed | A1 |
| 14.5.5 | Implement `json_parseable` - string contains valid JSON | None | src/metrics/string_checks.py | Low | Should | completed | A1 |
| 14.5.6 | Implement `encoding_check` - valid UTF-8 (no replacement chars) | None | src/metrics/string_checks.py | Medium | Could | completed | A1 |

---

## Phase 15: Additional Scopes

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 15.1 | Implement `each_row` scope for row-level expr validation | None | src/quivra/views/strategies.py | Medium | Must | completed | A1 |
| 15.2 | Implement `partitioned` scope - run checks per partition value | None | src/quivra/views/strategies.py | Medium | Should | completed | A1 |
| 15.3 | Implement `sampled` scope - random sample for expensive checks | None | src/quivra/views/strategies.py | Medium | Should | completed | A1 |
| 15.4 | Implement `windowed` scope - rolling time windows | None | src/quivra/views/strategies.py, docs/plans/PLAN_windowed_scope.md | High | Could | completed | A1 |
| 15.5 | Add `sample_size` and `sample_seed` config options for sampled scope | 15.3 | Config | Low | Should | completed | A1 |
| 15.6 | Add `window_size` and `window_unit` config for windowed scope | 15.4 | Config | Low | Could | completed | A1 |

---

## Phase 16: DSL Unification & Killer Features

### 16.1 Config DSL v2 Redesign

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.1.1 | ✅ **Create PLAN_dsl_v2.md** - unified DSL supporting all features | None | docs/plans/PLAN_dsl_v2.md | High | Must | done | |
| 16.1.2 | Define v2 Pydantic models with unified vocabulary | 16.1.1 | src/quivra/config/models.py | High | Must | completed (folded into config/models.py; the separate config/v2/ package was removed) | A1 |
| 16.1.3 | Implement `datasets:` block with inline source definitions | 16.1.2 | Simpler than v1 | Medium | Must | completed | A1 |
| 16.1.4 | Implement `checks:` block replacing analysis_tasks | 16.1.2 | Clearer naming | Medium | Must | completed | A1 |
| 16.1.5 | Implement `expect:` condition syntax replacing thresholds | 16.1.2 | More expressive | Medium | Must | completed | A1 |
| 16.1.6 | Implement `by_column:` syntax for per-column metrics | 16.1.4 | Cleaner than column_metrics | Medium | Should | completed | A1 |
| 16.1.7 | Implement cross-table `references:` syntax for RI checks | 16.1.2, 13.1 | FK validation | Medium | Should | completed | A1 |
| 16.1.8 | Implement `output:` block for result destinations | 16.1.2 | Replace CLI flags | Medium | Should | completed | A1 |
| 16.1.9 | Implement `settings:` block for global options | 16.1.2 | fail_fast, parallel, etc. | Low | Should | completed | A1 |
| 16.1.10 | Generate JSON Schema from v2 Pydantic models | 16.1.2 | IDE autocomplete | Medium | Should | completed | A1 |
| 16.1.11 | Implement backward compatibility layer for v1 configs | 16.1.2-16.1.9 | Auto-detect version | High | Must | completed | A1 |
| 16.1.12 | Create `quivra migrate config` CLI command | 16.1.11 | v1 → v2 conversion | Medium | Should | completed | A1 |
| 16.1.13 | Document DSL v2 with comprehensive examples | 16.1.2-16.1.9 | docs/CONFIG_REFERENCE_V2.md | Medium | Must | completed | A1 |
| 16.1.14 | Create ADR for DSL v2 design decisions | 16.1.1 | docs/ADR/0023-dsl-v2.md | Low | Should | completed | A1 |

### 16.2 Data Contracts

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.2.1 | ✅ **Create PLAN_data_contracts.md** | None | docs/plans/PLAN_data_contracts.md | Medium | Should | done | |
| 16.2.2 | Define Contract Pydantic models (schema, SLAs, ownership) | 16.2.1 | src/quivra/contracts/models.py | Medium | Should | completed | A1 |
| 16.2.3 | Implement contract YAML parser | 16.2.2 | src/quivra/contracts/parser.py | Medium | Should | completed | A1 |
| 16.2.4 | Implement `quivra contract lint` - validate contract syntax | 16.2.3 | CLI | Low | Should | completed | A1 |
| 16.2.5 | Map contract constraints to Quivra metrics | 16.2.2 | src/quivra/contracts/mapper.py | Medium | Should | completed | A1 |
| 16.2.6 | Implement `quivra contract verify` - validate data against contract | 16.2.5 | CLI | Medium | Should | completed | A1 |
| 16.2.7 | Implement `quivra contract init` - generate contract from data | 16.2.2, 12.4 | Uses inference | Medium | Should | completed | A2 |
| 16.2.8 | Implement contract version diffing - detect breaking changes | 16.2.2 | src/quivra/contracts/differ.py | High | Could | not-started | |
| 16.2.9 | Implement `quivra contract diff` CLI command | 16.2.8 | CLI | Low | Could | not-started | |
| 16.2.10 | Implement `quivra contract docs` - generate markdown from contract | 16.2.2 | Documentation | Low | Could | completed | A1 |
| 16.2.11 | Add `contract:` reference in dataset config | 16.2.3, 16.1.3 | Link datasets to contracts | Low | Should | completed | A2 |
| 16.2.12 | Document contract workflow with examples | 16.2.6, 16.2.7 | docs/CONTRACTS.md | Low | Should | completed | A1 |

### 16.3 Anomaly Detection

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.3.1 | ✅ **Create PLAN_anomaly_detection.md** | None | docs/plans/PLAN_anomaly_detection.md | High | Should | done | |
| 16.3.2 | Define Baseline and AnomalyResult models | 16.3.1 | src/quivra/anomaly/models.py | Medium | Should | completed | A1 |
| 16.3.3 | Implement BaselineStore - persist/load baselines | 16.3.2 | src/quivra/anomaly/baseline.py | Medium | Should | completed | A1 |
| 16.3.4 | Implement ZScoreDetector | 16.3.2 | src/quivra/anomaly/detectors.py | Medium | Should | completed | A1 |
| 16.3.5 | Implement IQRDetector | 16.3.4 | src/quivra/anomaly/detectors.py | Low | Should | completed | A1 |
| 16.3.6 | Implement MADDetector | 16.3.4 | src/quivra/anomaly/detectors.py | Low | Could | completed | A1 |
| 16.3.7 | Implement `quivra watch learn` - build baseline from runs | 16.3.3, 16.3.4 | CLI | Medium | Should | completed | A1 |
| 16.3.8 | Implement `quivra watch run` - detect anomalies | 16.3.7 | CLI | Medium | Should | completed | A1 |
| 16.3.9 | Implement `quivra watch status` - show baseline stats | 16.3.3 | CLI | Low | Should | completed | A1 |
| 16.3.10 | Add `anomaly:` block to check config | 16.3.4, 16.1.4 | Config integration | Medium | Should | completed | A1 |
| 16.3.11 | Implement sensitivity levels (low/medium/high) | 16.3.4 | Configurable thresholds | Low | Should | completed | A1 |
| 16.3.12 | Implement trend detection (gradual drift) | 16.3.3 | Linear regression | High | Could | not-started | |
| 16.3.13 | Implement baseline expiry and rolling windows | 16.3.3 | Recency weighting | Medium | Could | not-started | |
| 16.3.14 | Document anomaly detection workflow | 16.3.7, 16.3.8 | docs/ANOMALY_DETECTION.md | Low | Should | completed | A1 |

### 16.4 Lineage & Impact Analysis

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.4.1 | ✅ **Create PLAN_lineage.md** | None | docs/plans/PLAN_lineage.md | Medium | Should | done | |
| 16.4.2 | Define Node, Edge, LineageGraph models | 16.4.1 | src/quivra/lineage/models.py | Medium | Should | completed | A1 |
| 16.4.3 | Implement graph builder from config | 16.4.2 | src/quivra/lineage/builder.py | Medium | Should | completed | A1 |
| 16.4.4 | Implement Mermaid renderer | 16.4.3 | src/quivra/lineage/renderers/ | Low | Should | completed | A1 |
| 16.4.5 | Implement DOT (Graphviz) renderer | 16.4.3 | src/quivra/lineage/renderers/ | Low | Should | completed | A1 |
| 16.4.6 | Implement `quivra lineage show` CLI command | 16.4.4, 16.4.5 | CLI | Low | Should | completed | A1 |
| 16.4.7 | Implement impact analysis - column removal | 16.4.3 | src/quivra/lineage/analyzer.py | Medium | Should | completed | A1 |
| 16.4.8 | Implement impact analysis - dataset removal | 16.4.7 | src/quivra/lineage/analyzer.py | Low | Should | completed | A1 |
| 16.4.9 | Implement `quivra lineage impact` CLI command | 16.4.7 | CLI | Low | Should | completed | A1 |
| 16.4.10 | Implement `quivra lineage deps` - reverse dependency lookup | 16.4.3 | CLI | Low | Could | completed | A1 |
| 16.4.11 | Implement `quivra lineage validate` - detect broken refs | 16.4.3 | CLI | Medium | Should | completed | A1 |
| 16.4.12 | Implement HTML interactive renderer | 16.4.3 | D3.js or Cytoscape | High | Could | not-started | |
| 16.4.13 | Document lineage features | 16.4.6, 16.4.9 | docs/LINEAGE.md | Low | Should | completed | A1 |

### 16.5 Test Data Generation

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.5.1 | ✅ **Create PLAN_test_data_generation.md** | None | docs/plans/PLAN_test_data_generation.md | Medium | Should | done | |
| 16.5.2 | Define ColumnSpec, TableSpec, GenerationPlan models | 16.5.1 | src/quivra/generate/models.py | Medium | Should | completed | A1 |
| 16.5.3 | Implement numeric column generator (uniform, normal) | 16.5.2 | src/quivra/generate/strategies/ | Medium | Should | completed | A1 |
| 16.5.4 | Implement string column generator (random, regex) | 16.5.2 | src/quivra/generate/strategies/ | Medium | Should | completed | A1 |
| 16.5.5 | Implement datetime column generator | 16.5.2 | src/quivra/generate/strategies/ | Low | Should | completed | A1 |
| 16.5.6 | Implement boolean column generator | 16.5.2 | src/quivra/generate/strategies/ | Low | Should | completed | A1 |
| 16.5.7 | Implement generation planner from config | 16.5.2 | src/quivra/generate/planner.py | Medium | Should | completed | A1 |
| 16.5.8 | Implement `quivra generate` CLI command | 16.5.7 | CLI | Medium | Should | completed | A1 |
| 16.5.9 | Implement FK-aware generation (parent → child order) | 16.5.7, 13.1 | Topological sort | High | Could | not-started | |
| 16.5.10 | Implement `--fail-check` flag for negative tests | 16.5.7 | Constraint inversion | High | Could | not-started | |
| 16.5.11 | Implement `--edge-cases` flag for boundary values | 16.5.7 | Edge case strategies | Medium | Could | not-started | |
| 16.5.12 | Add Faker integration for realistic data (optional dep) | 16.5.4 | Names, addresses, etc. | Medium | Could | not-started | |
| 16.5.13 | Document test data generation | 16.5.8 | docs/TEST_DATA.md | Low | Should | completed | A1 |

### 16.6 Diff Mode

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.6.1 | ✅ **Create PLAN_diff_mode.md** | None | docs/plans/PLAN_diff_mode.md | Medium | Should | done | |
| 16.6.2 | Define SchemaDiff, StatsDiff, RowDiff models | 16.6.1 | src/quivra/diff/models.py | Medium | Should | completed | A1 |
| 16.6.3 | Implement schema comparison | 16.6.2 | src/quivra/diff/schema.py | Medium | Should | completed | A1 |
| 16.6.4 | Implement statistical comparison (row count, aggregates) | 16.6.2 | src/quivra/diff/stats.py | Medium | Should | completed | A1 |
| 16.6.5 | Implement console renderer for diff output | 16.6.3, 16.6.4 | Colored output | Low | Should | completed | A1 |
| 16.6.6 | Implement `quivra diff` CLI command | 16.6.5 | CLI | Low | Should | completed | A1 |
| 16.6.7 | Implement `--schema-only` flag for fast comparison | 16.6.3 | CLI option | Low | Should | completed | A1 |
| 16.6.8 | Implement JSON output format | 16.6.2 | Machine-readable | Low | Should | completed | A1 |
| 16.6.9 | Implement row-level diff with key matching | 16.6.2 | src/quivra/diff/rows.py | High | Could | not-started | |
| 16.6.10 | Implement `--key` flag for row matching | 16.6.9 | CLI option | Low | Could | not-started | |
| 16.6.11 | Implement directory diff (multiple tables) | 16.6.3 | Match files by name | Medium | Could | not-started | |
| 16.6.12 | Implement HTML diff report | 16.6.4 | Interactive | High | Could | not-started | |
| 16.6.13 | Document diff mode | 16.6.6 | docs/DIFF.md | Low | Should | completed | A1 |

### 16.7 Profile Mode

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.7.1 | ✅ **Create PLAN_profile_mode.md** | None | docs/plans/PLAN_profile_mode.md | Medium | Should | done | |
| 16.7.2 | Define TableProfile, ColumnProfile models | 16.7.1 | src/quivra/profile/models.py | Medium | Should | completed | A1 |
| 16.7.3 | Implement numeric column analyzer | 16.7.2 | src/quivra/profile/analyzers/ | Medium | Should | completed | A1 |
| 16.7.4 | Implement string column analyzer | 16.7.2 | src/quivra/profile/analyzers/ | Medium | Should | completed | A1 |
| 16.7.5 | Implement datetime column analyzer | 16.7.2 | src/quivra/profile/analyzers/ | Medium | Should | completed | A1 |
| 16.7.6 | Implement boolean column analyzer | 16.7.2 | src/quivra/profile/analyzers/ | Low | Should | completed | A1 |
| 16.7.7 | Implement pattern detection (email, URL, phone) | 16.7.4 | src/quivra/profile/patterns.py | Medium | Should | completed | A1 |
| 16.7.8 | Implement insights/warnings generator | 16.7.3-16.7.6 | src/quivra/profile/insights.py | Medium | Should | completed | A1 |
| 16.7.9 | Implement console renderer for profile | 16.7.2 | Pretty tables | Low | Should | completed | A1 |
| 16.7.10 | Implement `quivra profile` CLI command | 16.7.9 | CLI | Low | Should | completed | A1 |
| 16.7.11 | Implement JSON output format | 16.7.2 | Machine-readable | Low | Should | completed | A1 |
| 16.7.12 | Implement HTML profile report | 16.7.2 | With histograms | High | Could | not-started | |
| 16.7.13 | Implement `--minimal` flag for fast profiling | 16.7.10 | Skip expensive ops | Low | Should | completed | A1 |
| 16.7.14 | Integration: profile → infer config | 16.7.2, 12.4 | Pipeline | Medium | Should | not-started | |
| 16.7.15 | Document profile mode | 16.7.10 | docs/PROFILING.md | Low | Should | completed | A1 |

### 16.8 Great Expectations Migration

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 16.8.1 | ✅ **Create PLAN_gx_migration.md** | None | docs/plans/PLAN_gx_migration.md | Medium | Should | done | |
| 16.8.2 | Implement GX suite JSON parser | 16.8.1 | src/quivra/migrate/gx/parser.py | Medium | Should | completed | A2 |
| 16.8.3 | Create expectation → metric mapping registry | 16.8.1 | src/quivra/migrate/gx/mappings.py | Medium | Should | completed | A2 |
| 16.8.4 | Implement core expectation mappings (15 most common) | 16.8.3 | See PLAN_gx_migration.md | Medium | Should | completed | A2 |
| 16.8.5 | Implement Quivra config generator from mappings | 16.8.4 | src/quivra/migrate/gx/generator.py | Medium | Should | completed | A2 |
| 16.8.6 | Implement `quivra migrate gx` CLI command | 16.8.5 | CLI | Low | Should | completed | A2 |
| 16.8.7 | Implement migration report (success, partial, unsupported) | 16.8.5 | Console output | Low | Should | completed | A2 |
| 16.8.8 | Implement extended expectation mappings | 16.8.4 | Additional expectations | Medium | Could | not-started | |
| 16.8.9 | Implement `--preview` flag for dry run | 16.8.6 | CLI option | Low | Should | completed | A2 |
| 16.8.10 | Document GX migration path | 16.8.6 | docs/MIGRATING_FROM_GX.md | Low | Must | completed | A2 |
| 16.8.11 | Add GX migration examples | 16.8.10 | examples/migrate/ | Low | Should | completed | A2 |

---

## Phase 17: Runtime Infrastructure (Production Hardening)

This phase addresses 18 design gaps identified during the architecture audit, focusing on production-readiness, operational resilience, and developer experience.

### 17.1 Cancellation Support (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.1.1 | Create `src/quivra/cancellation/` package | None | PLAN_signal_handling.md | Low | Must | completed | A1 |
| 17.1.2 | Implement `CancellationToken` class (is_cancelled, cancel()) | 17.1.1 | Core cancellation logic | Low | Must | completed | A1 |
| 17.1.3 | Update `evaluator.py` to accept optional `CancellationToken` | 17.1.2 | Library support | Medium | Must | completed | A1 |
| 17.1.4 | Update `ingest.py` to accept optional `CancellationToken` | 17.1.2 | Library support | Medium | Must | completed | A1 |
| 17.1.5 | **CLI:** Implement `SignalHandler` in `src/quivra/cli/signals.py` | 17.1.2 | CLI integration | Medium | Must | completed | A1 |
| 17.1.6 | **CLI:** Integrate signal handler with CLI entry point | 17.1.5 | CLI integration | Low | Must | completed | A1 |
| 17.1.7 | Write unit tests for CancellationToken | 17.1.2 | tests/unit/ | Low | Must | completed | A1 |
| 17.1.8 | Write integration tests for CLI signal handling | 17.1.6 | tests/integration/ | Medium | Should | not-started | |
| 17.1.9 | Document cancellation usage for library users | 17.1.2 | docs/LIBRARY_USAGE.md | Low | Should | completed | A1 |

### 17.2 Progress Reporting (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.2.1 | Define `ProgressCallback` protocol (Callable[[int, int], None]) | None | PLAN_progress_indicators.md | Low | Must | completed | A1 |
| 17.2.2 | Update `ingest.py` to accept optional `on_progress` callback | 17.2.1 | Library support | Medium | Must | completed | A1 |
| 17.2.3 | Update `evaluator.py` to accept optional `on_progress` callback | 17.2.1 | Library support | Medium | Must | completed | A1 |
| 17.2.4 | **CLI:** Create `RichProgressAdapter` in `src/quivra/cli/progress.py` | 17.2.1 | CLI integration | Medium | Must | completed | A1 |
| 17.2.5 | **CLI:** Integrate adapter with CLI commands | 17.2.4 | CLI integration | Low | Must | completed | A1 |
| 17.2.6 | Write unit tests for progress callbacks | 17.2.3 | tests/unit/ | Low | Should | completed | A1 |
| 17.2.7 | Document progress callback usage | 17.2.1 | docs/LIBRARY_USAGE.md | Low | Should | completed | A1 |

### 17.3 Timeout Management (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.3.1 | Define `TimeoutContext` class (wrapping `signal.setitimer` or threading) | None | PLAN_timeout_config.md | Medium | Must | completed | A1 |
| 17.3.2 | Update `ingest.py` to accept `timeout_ctx` | 17.3.1 | Library support | Medium | Must | completed | A1 |
| 17.3.3 | Update `evaluator.py` to accept `timeout_ctx` | 17.3.1 | Library support | Medium | Must | completed | A1 |
| 17.3.4 | **CLI:** Add `--timeout` flag to CLI commands | 17.3.1 | CLI integration | Low | Must | completed | A1 |
| 17.3.5 | **CLI:** Pass timeout context from CLI to library | 17.3.4 | CLI integration | Low | Must | completed | A1 |
| 17.3.6 | Write unit tests for timeout context | 17.3.1 | tests/unit/ | Medium | Must | completed | A1 |
| 17.3.7 | Document timeout usage | 17.3.1 | docs/LIBRARY_USAGE.md | Low | Should | completed | A1 |

### 17.4 Parallel Execution (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.4.1 | Update `ingest/__init__.py` or `core.py` to accept optional `concurrent.futures.Executor` | None | Library support | Medium | Should | completed | A1 |
| 17.4.2 | Update `evaluator.py` to accept optional `concurrent.futures.Executor` | None | Library support | Medium | Should | completed | A1 |
| 17.4.3 | Implement parallel source loading logic | 17.4.1 | Use executor.map | Medium | Should | completed | A1 |
| 17.4.4 | Implement parallel metric evaluation logic | 17.4.2 | Use executor.submit | Medium | Should | completed | A1 |
| 17.4.5 | **CLI:** Configure `ProcessPoolExecutor` based on flags | 17.4.3 | CLI integration | Low | Should | completed | A1 |
| 17.4.6 | **CLI:** Add `--parallel` and `--workers` flags | 17.4.5 | CLI option | Low | Should | completed | A1 |
| 17.4.7 | Write unit tests for parallel execution | 17.4.4 | tests/unit/ | Medium | Should | completed | A1 |
| 17.4.8 | Document parallel execution usage | 17.4.1 | docs/PERFORMANCE.md | Low | Should | completed | A1 |

### 17.5 Retry Logic (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.5.1 | Define `RetryPolicy` dataclass (attempts, backoff, exceptions) | None | PLAN_retry_logic.md | Low | Should | completed | A1 |
| 17.5.2 | Implement simple retry decorator using `RetryPolicy` | 17.5.1 | Core logic | Low | Should | completed | A1 |
| 17.5.3 | Update `ingest.py` (remote sources) to accept `retry_policy` | 17.5.2 | Library support | Medium | Should | completed | A1 |
| 17.5.4 | **CLI:** Configure default retry policy from flags | 17.5.3 | CLI integration | Low | Should | completed | A1 |
| 17.5.5 | **CLI:** Add `--retry-attempts` flag | 17.5.4 | CLI option | Low | Should | completed | A1 |
| 17.5.6 | Write unit tests for retry logic | 17.5.2 | tests/unit/ | Medium | Should | completed | A1 |
| 17.5.7 | Document retry usage | 17.5.1 | docs/LIBRARY_USAGE.md | Low | Should | completed | A1 |

### 17.6 Log Redaction (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.6.1 | Create `src/quivra/redaction.py` (deviated from pkg for safety) | None | PLAN_log_redaction.md | Low | Should | completed | A1 |
| 17.6.2 | Define `SecretPattern` dataclass | 17.6.1 | Pattern registry | Low | Should | completed | A1 |
| 17.6.3 | Implement `RedactingFilter(logging.Filter)` | 17.6.2 | Standard logging filter | Medium | Should | completed | A1 |
| 17.6.4 | Implement default secret patterns (AWS, passwords) | 17.6.2 | Regex patterns | Medium | Should | completed | A1 |
| 17.6.5 | **CLI:** Configure logger with `RedactingFilter` | 17.6.3 | CLI integration | Low | Should | completed | A1 |
| 17.6.6 | **CLI:** Add `--redact-secrets` flag | 17.6.5 | CLI option | Low | Should | completed | A1 |
| 17.6.7 | Write unit tests for RedactingFilter | 17.6.3 | tests/unit/ | Medium | Should | completed | A1 |
| 17.6.8 | Document `RedactingFilter` usage | 17.6.3 | docs/SECURITY.md | Low | Should | completed | A1 |

### 17.7 Output Control (Library-First)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.7.1 | Audit library for `print()` calls (replace with `logger`) | None | Code cleanup | Low | Should | completed | A1 |
| 17.7.2 | **CLI:** Implement `configure_logging(verbosity)` | 17.7.1 | src/quivra/cli/log.py | Low | Should | completed | A1 |
| 17.7.3 | **CLI:** Map `--quiet`/`--verbose` to log levels | 17.7.2 | CLI integration | Low | Should | completed | A1 |
| 17.7.4 | **CLI:** Integrate `RichHandler` for console output | 17.7.2 | Pretty logging | Low | Should | completed | A1 |
| 17.7.5 | Write unit tests for log configuration | 17.7.2 | tests/unit/ | Low | Should | completed | A1 |
| 17.7.6 | Document verbosity flags | 17.7.3 | docs/CLI.md | Low | Should | completed | A1 |

### 17.8 Auto-Sampling

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.8.1 | Create `src/quivra/sampling/` package | None | PLAN_auto_sampling.md | Low | Should | completed | A1 |
| 17.8.2 | Define SamplingStrategy enum | 17.8.1 | head/tail/random/stratified | Low | Should | completed | A1 |
| 17.8.3 | Implement SamplingConfig model | 17.8.2 | Config schema | Low | Should | completed | A1 |
| 17.8.4 | Implement DataSampler class | 17.8.3 | Core sampling engine | Medium | Should | completed | A1 |
| 17.8.5 | Implement head/tail sampling | 17.8.4 | First/last N rows | Low | Should | completed | A1 |
| 17.8.6 | Implement random sampling | 17.8.4 | Random N rows | Medium | Should | completed | A1 |
| 17.8.7 | Implement stratified sampling | 17.8.4 | By column values | High | Could | completed | A1 |
| 17.8.8 | Integrate with data loading | 17.8.4 | Auto-sample large files | Medium | Should | completed | A1 |
| 17.8.9 | Add source-level sampling config | 17.8.3 | Per-source YAML | Low | Should | completed | A1 |
| 17.8.10 | Add `--sample` CLI flag | 17.8.4 | Quick sample mode | Low | Should | completed | A1 |
| 17.8.11 | Add `--sample-size` CLI flag | 17.8.4 | Row count | Low | Should | completed | A1 |
| 17.8.12 | Add warning when sampling active | 17.8.8 | User notification | Low | Should | completed | A1 |
| 17.8.13 | Write unit tests for sampling | 17.8.4 | tests/unit/ | Medium | Should | completed | A1 |
| 17.8.14 | Test sampling determinism | 17.8.6 | Reproducible results | Medium | Should | completed | A1 |
| 17.8.15 | Benchmark sampling performance | 17.8.8 | benchmarks/ | Low | Could | completed | A1 |
| 17.8.16 | Document sampling strategies | 17.8.10 | docs/PERFORMANCE.md | Low | Should | completed | A1 |

### 17.9 Config Schema Versioning

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.9.1 | Define SchemaVersion dataclass | None | PLAN_config_versioning.md | Low | Should | completed | A1 |
| 17.9.2 | Implement VersionDetector | 17.9.1 | Infer version from config | Medium | Should | completed | A1 |
| 17.9.3 | Implement Migration base class | 17.9.1 | Migration interface | Low | Should | completed | A1 |
| 17.9.4 | Implement ConfigMigrator | 17.9.3 | Run migrations | Medium | Should | completed | A1 |
| 17.9.5 | Implement v1→v2 migration | 17.9.4 | First migration | Medium | Should | completed | A1 |
| 17.9.6 | Add version field to config schema | 17.9.1 | Explicit versioning | Low | Should | completed | A1 |
| 17.9.7 | Add `quivra migrate` CLI command | 17.9.4 | Upgrade configs | Low | Should | completed | A1 |
| 17.9.8 | Add `--backup` flag to migrate | 17.9.7 | Safety copy | Low | Should | completed | A1 |
| 17.9.9 | Add version warnings on load | 17.9.2 | Deprecation notices | Low | Should | completed | A1 |
| 17.9.10 | Add `--dry-run` to migrate | 17.9.7 | Preview changes | Low | Should | completed | A1 |
| 17.9.11 | Write unit tests for versioning | 17.9.4 | tests/unit/ | Medium | Should | completed | A1 |
| 17.9.12 | Test migration idempotency | 17.9.5 | Repeated migrations | Low | Should | completed | A1 |
| 17.9.13 | Test version detection heuristics | 17.9.2 | Edge cases | Medium | Should | completed | A1 |
| 17.9.14 | Document config versioning | 17.9.7 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A1 |

### 17.10 Memory Limits

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.10.1 | Add psutil to optional dependencies | None | pyproject.toml | Low | Could | completed | A1 |
| 17.10.2 | Create `src/quivra/memory/` package | 17.10.1 | PLAN_memory_limits.md | Low | Could | completed | A1 |
| 17.10.3 | Implement MemoryConfig model | 17.10.2 | Config schema | Low | Could | completed | A1 |
| 17.10.4 | Implement MemoryEstimator | 17.10.2 | Pre-load estimation | Medium | Could | not-started | |
| 17.10.5 | Implement MemoryMonitor | 17.10.2 | Runtime tracking | Medium | Could | not-started | |
| 17.10.6 | Implement MemoryManager | 17.10.4, 17.10.5 | Enforce limits | High | Could | not-started | |
| 17.10.7 | Integrate with data loading | 17.10.6 | Check before load | Medium | Could | not-started | |
| 17.10.8 | Implement streaming fallback | 17.10.7 | Switch to lazy eval | High | Could | not-started | |
| 17.10.9 | Add `--max-memory` CLI flag | 17.10.6 | Memory limit | Low | Could | not-started | |
| 17.10.10 | Add `runtime.memory` config section | 17.10.3 | YAML schema | Low | Could | completed | A1 |
| 17.10.11 | Add memory usage to metrics output | 17.10.5 | Observability | Low | Could | not-started | |
| 17.10.12 | Implement garbage collection hints | 17.10.5 | Manual GC trigger | Low | Could | not-started | |
| 17.10.13 | Write unit tests for memory | 17.10.6 | tests/unit/ | Medium | Could | not-started | |
| 17.10.14 | Test memory limit enforcement | 17.10.7 | Integration test | High | Could | not-started | |
| 17.10.15 | Benchmark memory estimation accuracy | 17.10.4 | benchmarks/ | Medium | Could | not-started | |
| 17.10.16 | Document memory configuration | 17.10.9 | docs/PERFORMANCE.md | Low | Could | not-started | |

### 17.11 Rate Limiting

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.11.1 | Create `src/quivra/ratelimit/` package | None | PLAN_rate_limiting.md | Low | Could | completed | A1 |
| 17.11.2 | Implement RateLimitConfig model | 17.11.1 | Config schema | Low | Could | completed | A1 |
| 17.11.3 | Implement TokenBucket algorithm | 17.11.1 | Core rate limiter | Medium | Could | not-started | |
| 17.11.4 | Implement ConcurrentLimiter | 17.11.1 | Max concurrent requests | Medium | Could | not-started | |
| 17.11.5 | Implement RateLimiter facade | 17.11.3, 17.11.4 | Combined limiter | Medium | Could | not-started | |
| 17.11.6 | Integrate with remote sources | 17.11.5 | S3/HTTP throttling | Medium | Could | not-started | |
| 17.11.7 | Integrate with database queries | 17.11.5 | Query throttling | Medium | Could | not-started | |
| 17.11.8 | Add source-level rate config | 17.11.2 | Per-source YAML | Low | Could | completed | A1 |
| 17.11.9 | Add `runtime.rate_limit` config | 17.11.2 | Global defaults | Low | Could | completed | A1 |
| 17.11.10 | Add rate limit logging | 17.11.5 | Throttle events | Low | Could | not-started | |
| 17.11.11 | Write unit tests for rate limiting | 17.11.5 | tests/unit/ | Medium | Could | not-started | |
| 17.11.12 | Test token bucket behavior | 17.11.3 | Algorithm correctness | Medium | Could | not-started | |
| 17.11.13 | Test concurrent limiting | 17.11.4 | Threading tests | Medium | Could | not-started | |
| 17.11.14 | Document rate limiting | 17.11.8 | docs/CONFIG_REFERENCE.md | Low | Could | completed | A1 |

### 17.12 Shell Completion

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.12.1 | Add `quivra --install-completion` command | None | PLAN_shell_completion.md | Low | Could | completed | A1 |
| 17.12.2 | Add `quivra --show-completion` command | 17.12.1 | Display script | Low | Could | completed | A1 |
| 17.12.3 | Test bash completion installation | 17.12.1 | Manual testing | Low | Could | completed | A1 |
| 17.12.4 | Test zsh completion installation | 17.12.1 | Manual testing | Low | Could | completed | A1 |
| 17.12.5 | Test fish completion installation | 17.12.1 | Manual testing | Low | Could | completed | A1 |
| 17.12.6 | Implement config file autocompletion | 17.12.1 | Glob patterns | Medium | Could | not-started | |
| 17.12.7 | Implement output format completion | 17.12.1 | Enum values | Low | Could | completed | A1 |
| 17.12.8 | Add completion to installation docs | 17.12.1 | docs/GETTING_STARTED.md | Low | Could | completed | A1 |
| 17.12.9 | Add completion scripts to repo | 17.12.1 | completions/ dir | Low | Could | completed | A1 |
| 17.12.10 | Test completion with special chars | 17.12.6 | Edge cases | Low | Could | not-started | |
| 17.12.11 | Document shell completion setup | 17.12.8 | docs/CLI.md | Low | Could | completed | A1 |

### 17.13 Validation Output

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.13.1 | Define ValidationError code scheme | None | PLAN_validation_output.md | Low | Should | completed | A1 |
| 17.13.2 | Define ValidationResult model | 17.13.1 | Result structure | Low | Should | completed | A1 |
| 17.13.3 | Implement JSON error formatter | 17.13.2 | Machine-readable | Medium | Should | completed | A1 |
| 17.13.4 | Implement YAML error formatter | 17.13.2 | Human-readable | Low | Should | completed | A1 |
| 17.13.5 | Implement JUnit XML formatter | 17.13.2 | CI integration | Medium | Should | completed | A1 |
| 17.13.6 | Implement SARIF formatter | 17.13.2 | GitHub integration | High | Could | not-started | |
| 17.13.7 | Add `--format` flag for validate | 17.13.3 | Output format | Low | Should | completed | A1 |
| 17.13.8 | Add `--output` flag for validate | 17.13.3 | Write to file | Low | Should | completed | A1 |
| 17.13.9 | Add error codes to all validators | 17.13.1 | Consistent codes | Medium | Should | completed | A1 |
| 17.13.10 | Add fix suggestions to errors | 17.13.2 | Actionable messages | Medium | Should | completed | A1 |
| 17.13.11 | Add context to error messages | 17.13.2 | Line numbers, etc. | Medium | Should | completed | A1 |
| 17.13.12 | Write unit tests for formatters | 17.13.3 | tests/unit/ | Medium | Should | completed | A1 |
| 17.13.13 | Test JUnit integration with CI | 17.13.5 | Integration test | Low | Should | completed | A1 |
| 17.13.14 | Test SARIF with GitHub | 17.13.6 | Integration test | Medium | Could | not-started | |
| 17.13.15 | Document validation output | 17.13.7 | docs/CLI.md | Low | Should | completed | A1 |

### 17.14 Dry-Run Mode

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.14.1 | Define DryRunLevel enum | None | PLAN_dry_run.md | Low | Should | completed | A1 |
| 17.14.2 | Implement DryRunConfig model | 17.14.1 | Config schema | Low | Should | completed | A1 |
| 17.14.3 | Implement DryRunExecutor | 17.14.2 | Core dry-run engine | Medium | Should | completed | A1 |
| 17.14.4 | Implement config validation only | 17.14.3 | Parse without execute | Low | Should | completed | A1 |
| 17.14.5 | Implement source checking (exists) | 17.14.3 | Verify sources exist | Medium | Should | completed | A1 |
| 17.14.6 | Implement metric discovery | 17.14.3 | List metrics to run | Low | Should | completed | A1 |
| 17.14.7 | Add `--dry-run` CLI flag | 17.14.3 | CLI option | Low | Should | completed | A1 |
| 17.14.8 | Add `--plan` CLI alias | 17.14.7 | Terraform-style | Low | Should | completed | A1 |
| 17.14.9 | Implement execution plan output | 17.14.6 | What would run | Medium | Should | completed | A1 |
| 17.14.10 | Write unit tests for dry-run | 17.14.3 | tests/unit/ | Medium | Should | completed | A1 |
| 17.14.11 | Test dry-run with missing sources | 17.14.5 | Error handling | Low | Should | completed | A1 |
| 17.14.12 | Document dry-run mode | 17.14.7 | docs/CLI.md | Low | Should | completed | A1 |

### 17.15 Config Inheritance

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.15.1 | Define extends/includes config fields | None | PLAN_config_inheritance.md | Low | Could | completed | A1 |
| 17.15.2 | Implement ConfigResolver | 17.15.1 | Resolve references | Medium | Could | completed | A1 |
| 17.15.3 | Implement deep merge logic | 17.15.2 | Merge configs | High | Could | not-started | |
| 17.15.4 | Implement cycle detection | 17.15.2 | Prevent infinite loops | Medium | Could | not-started | |
| 17.15.5 | Implement remote config fetching | 17.15.2 | HTTP/S3 configs | High | Could | not-started | |
| 17.15.6 | Add inheritance to config schema | 17.15.1 | Pydantic model | Low | Could | completed | A1 |
| 17.15.7 | Implement override precedence | 17.15.3 | Child overrides parent | Medium | Could | not-started | |
| 17.15.8 | Add `--show-resolved` CLI flag | 17.15.2 | Debug merged config | Low | Could | completed | A1 |
| 17.15.9 | Write unit tests for inheritance | 17.15.3 | tests/unit/ | Medium | Could | not-started | |
| 17.15.10 | Test cycle detection | 17.15.4 | Error handling | Low | Could | not-started | |
| 17.15.11 | Test remote config loading | 17.15.5 | Integration test | Medium | Could | not-started | |
| 17.15.12 | Test deep merge edge cases | 17.15.3 | Complex configs | Medium | Could | not-started | |
| 17.15.13 | Document config inheritance | 17.15.8 | docs/CONFIG_REFERENCE.md | Low | Could | completed | A1 |

### 17.16 Health Check Endpoint

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.16.1 | Create `src/quivra/health/` package | None | PLAN_health_check.md | Low | Should | completed | A1 |
| 17.16.2 | Implement HealthStatus singleton | 17.16.1 | Status tracking | Medium | Should | completed | A1 |
| 17.16.3 | Implement ServiceState enum | 17.16.1 | Service states | Low | Should | completed | A1 |
| 17.16.4 | Implement minimal HTTP server | 17.16.2 | Background server | Medium | Should | completed | A1 |
| 17.16.5 | Add /health liveness endpoint | 17.16.4 | Kubernetes liveness | Low | Should | completed | A1 |
| 17.16.6 | Add /ready readiness endpoint | 17.16.4 | Kubernetes readiness | Low | Should | completed | A1 |
| 17.16.7 | Add /metrics Prometheus endpoint | 17.16.4 | Monitoring | Medium | Could | completed | A1 |
| 17.16.8 | Add /status JSON endpoint | 17.16.4 | Detailed status | Low | Could | completed | A1 |
| 17.16.9 | Add `--health-port` CLI flag | 17.16.4 | CLI option | Low | Should | completed | A1 |
| 17.16.10 | Integrate with watch mode | 17.16.4 | Long-running mode | Medium | Could | completed | A1 |
| 17.16.11 | Add `runtime.health` config schema | 17.16.2 | YAML config | Low | Could | completed | A1 |
| 17.16.12 | Write unit tests for health endpoints | 17.16.4 | tests/unit/ | Medium | Should | completed | A1 |
| 17.16.13 | Document Kubernetes integration | 17.16.9 | docs/DEPLOYMENT.md | Low | Should | completed | A1 |

### 17.17 Graceful Degradation

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.17.1 | Define ExecutionStatus enum | None | PLAN_graceful_degradation.md | Low | Should | completed | A1 |
| 17.17.2 | Implement SourceResult dataclass | 17.17.1 | Result model | Low | Should | completed | A1 |
| 17.17.3 | Implement MetricResult dataclass | 17.17.1 | Result model | Low | Should | completed | A1 |
| 17.17.4 | Implement ViewResult dataclass | 17.17.1 | Result model | Low | Should | completed | A1 |
| 17.17.5 | Implement RunResult with aggregations | 17.17.4 | Aggregated results | Medium | Should | completed | A1 |
| 17.17.6 | Implement DegradationMode enum | 17.17.1 | Mode options | Low | Should | completed | A1 |
| 17.17.7 | Implement DegradationConfig | 17.17.6 | Config schema | Low | Should | completed | A1 |
| 17.17.8 | Implement DegradationController | 17.17.7 | Core controller | High | Should | completed | A1 |
| 17.17.9 | Add threshold checking logic | 17.17.8 | Failure limits | Medium | Should | completed | A1 |
| 17.17.10 | Implement ResilientExecutor | 17.17.8 | Execution wrapper | High | Should | completed | A1 |
| 17.17.11 | Integrate degradation with source loading | 17.17.10 | src/quivra/ingest.py | Medium | Should | completed | A1 |
| 17.17.12 | Integrate degradation with metric eval | 17.17.10 | src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 17.17.13 | Add `--degradation` CLI flag | 17.17.8 | CLI option | Low | Should | completed | A1 |
| 17.17.14 | Update output formatters for partial | 17.17.5 | Partial result output | Medium | Should | completed | A1 |
| 17.17.15 | Implement partial success exit codes | 17.17.5 | 0/1/2 codes | Low | Should | completed | A1 |
| 17.17.16 | Write unit tests for degradation | 17.17.8 | tests/unit/ | Medium | Should | completed | A1 |
| 17.17.17 | Write integration tests for partial | 17.17.11 | tests/integration/ | Medium | Should | completed | A1 |
| 17.17.18 | Document degradation modes | 17.17.13 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A1 |

### 17.18 Resource Cleanup

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 17.18.1 | Implement CleanupPriority enum | None | PLAN_resource_cleanup.md | Low | Should | completed | A1 |
| 17.18.2 | Implement CleanupEntry dataclass | 17.18.1 | Cleanup registration | Low | Should | completed | A1 |
| 17.18.3 | Implement CleanupRegistry singleton | 17.18.2 | Central registry | Medium | Should | completed | A1 |
| 17.18.4 | Add atexit registration for cleanup | 17.18.3 | Guaranteed cleanup | Low | Should | completed | A1 |
| 17.18.5 | Implement ManagedResource base class | 17.18.3 | Resource interface | Medium | Should | completed | A1 |
| 17.18.6 | Implement ManagedTempFile | 17.18.5 | Temp file cleanup | Medium | Should | completed | A1 |
| 17.18.7 | Implement ManagedFileHandle | 17.18.5 | File handle cleanup | Low | Should | completed | A1 |
| 17.18.8 | Implement ManagedDBConnection | 17.18.5 | DB connection cleanup | Medium | Should | completed | A1 |
| 17.18.9 | Implement ManagedDataFrame | 17.18.5 | Memory cleanup | Low | Should | completed | A1 |
| 17.18.10 | Implement cleanup_scope context manager | 17.18.3 | Scoped cleanup | Medium | Should | completed | A1 |
| 17.18.11 | Implement @ensure_cleanup decorator | 17.18.10 | Function cleanup | Low | Should | completed | A1 |
| 17.18.12 | Integrate cleanup with signal handlers | 17.18.3, 17.1.3 | Signal cleanup | Medium | Should | completed | A1 |
| 17.18.13 | Update data loaders to use managed resources | 17.18.6 | src/quivra/ingest.py | High | Should | completed | A1 |
| 17.18.14 | Add cleanup action logging | 17.18.3 | Observability | Low | Should | completed | A1 |
| 17.18.15 | Write unit tests for cleanup registry | 17.18.3 | tests/unit/ | Medium | Should | completed | A1 |
| 17.18.16 | Write integration tests for cleanup | 17.18.12 | tests/integration/ | Medium | Should | completed | A1 |
| 17.18.17 | Document resource cleanup patterns | 17.18.11 | docs/DEBUGGING.md | Low | Should | completed | A1 |

---

---

## Phase 18: Documentation Audit & Polish (v0.2.0)

### Critical Path: Consistency & Completeness

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 18.1.1 | Audit `CLI.md` for completeness (all commands) | None | docs/CLI.md, docs/DOCS_AUDIT.md | Low | Must | completed | A1 |
| 18.1.2 | Audit `METRICS.md` for completeness (all built-in metrics) | None | docs/METRICS.md | Medium | Must | completed | A1 |
| 18.1.3 | Audit `LIBRARY_USAGE.md` for API accuracy | None | docs/LIBRARY_USAGE.md | Medium | Must | completed | A1 |
| 18.1.4 | Review `CONTRACTS.md` against implementation | 16.2 | docs/CONTRACTS.md | Low | Should | completed | A1 |
| 18.1.5 | Review `PROFILING.md` against implementation | 16.7 | docs/PROFILING.md | Low | Should | completed | A1 |
| 18.1.6 | Review `DIFF.md` against implementation | 16.6 | docs/DIFF.md | Low | Should | completed | A1 |
| 18.1.7 | Review `LINEAGE.md` against implementation | 16.4 | docs/LINEAGE.md | Low | Should | completed | A1 |
| 18.1.8 | Review `ANOMALY_DETECTION.md` against implementation | 16.3 | docs/ANOMALY_DETECTION.md | Low | Should | completed | A1 |
| 18.1.9 | Update `PLUGINS.md` terminology (data_sources → sources) | None | docs/PLUGINS.md | Low | Should | completed | A1 |
| 18.1.10 | Update `PLAN_output_plugins.md` terminology (ViewStrategy → Scope) | None | docs/plans/PLAN_output_plugins.md | Low | Should | skipped | A1 |
| 18.2.1 | Create `DEPLOYMENT.md` (Docker, K8s, CI/CD) | None | docs/DEPLOYMENT.md | Low | Should | completed | A1 |
| 18.2.2 | Archive `ROADMAP_v1.md` to `docs/archive/` | None | docs/archive/ | Low | Should | completed | A1 |
| 18.2.3 | Archive `PLAN.md` to `docs/archive/` | None | docs/archive/ | Low | Should | completed | A1 |
| 18.2.4 | Archive `PLAN_*.md` files to `docs/archive/` | None | docs/archive/ | Low | Should | completed | A1 |

---

## Phase 19: Audit Remediation (Code Quality & Tech Debt)

### 19.1: CI/CD & DevOps (Deferred)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.1.1 | Add workflow YAML files to `.github/workflows/` (currently empty) | None | .github/workflows/ | Medium | Should | deferred | |
| 19.1.2 | Configure Dependabot for dependency updates | 19.1.1 | .github/dependabot.yml | Low | Should | deferred | |
| 19.1.3 | Add CodeQL security scanning workflow | 19.1.1 | .github/workflows/codeql.yml | Low | Could | deferred | |
| 19.1.4 | Publish package to PyPI (currently local-only) | 19.1.1 | pyproject.toml | Medium | Should | deferred | |

### 19.2: Code Quality & Linting

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.2.1 | Fix 122 ruff linting errors across src/ | None | `ruff check src/` | Medium | Must | completed | A1 |
| 19.2.2 | Fix mypy type errors (687→609, 78 fixed) | None | `mypy src/quivra`, [PLAN](plans/PLAN_mypy_type_fixes.md) | High | Should | in-progress | A4 |
| 19.2.3 | Remove build artifacts from repo (build/, htmlcov/, .egg-info) | None | .gitignore | Low | Must | completed | A1 |
| 19.2.4 | Update .gitignore to prevent future artifact commits | 19.2.3 | .gitignore | Low | Must | completed | A1 |
| 19.2.5 | Fix infer command KeyError bug (sources dict→list format) | None | src/quivra/infer/generator.py | Low | Must | completed | A3 |

### 19.3: Test Suite Health

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.3.1 | Fix 10+ failing integration tests | None | tests/integration/ | Medium | Must | completed | A1 |
| 19.3.2 | Resolve test collection error in integration suite | None | pytest output | Low | Must | completed | A1 |
| 19.3.3 | Increase test coverage (currently ~78%) to 85%+ | 19.3.1 | pytest-cov | Medium | Should | in-progress | A3 |
| 19.3.4 | Fix integration test import error in `test_new_metrics.py` | None | tests/integration/test_new_metrics.py | Low | Should | completed | A3 |
| 19.3.5 | Resolve pytest import mismatch for duplicate `test_generator` modules | None | tests/generate/test_generator.py, tests/unit/migrate/gx/test_generator.py | Low | Should | completed | A3 |
| 19.3.6 | Fix LazyFrame rechunk usage in scope strategies | None | src/quivra/scopes/ | Low | Should | completed | A3 |
| 19.3.7 | Update Prometheus output tests to handle missing dependency stubs | None | tests/unit/test_output_prometheus.py | Low | Should | not-started | |
| 19.3.8 | Skip Delta Lake ingest tests when `deltalake` is not installed | None | tests/unit/test_ingest_delta.py | Low | Should | not-started | |
| 19.3.9 | Stabilize remote source integration tests (network/mock setup) | None | tests/integration/test_remote_sources.py | Medium | Should | not-started | |
| 19.3.10 | Fix JUnit CI integration test failures (XML output) | None | tests/integration/test_junit_ci_integration.py | Medium | Should | not-started | |
| 19.3.11 | Fix migrate generator KeyError on `sources`/`validate` output | None | src/quivra/migrate/gx/generator.py, tests/unit/migrate/gx/test_generator.py | Low | Should | not-started | |
| 19.3.12 | Fix parallel execution error handling test failures | None | tests/unit/test_parallel.py | Low | Should | not-started | |

### 19.4: Large File Refactoring

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.4.1 | Refactor `cli/main.py` (1018 lines) - extract command handlers | None | src/quivra/cli/main.py | High | Should | completed | A3 |
| 19.4.2 | Refactor `builder/interactive.py` (984 lines) - split by wizard step | None | src/quivra/builder/interactive.py | High | Should | completed | A3 |
| 19.4.3 | Refactor `scopes/strategies.py` (968 lines) - one strategy per file | None | src/quivra/scopes/strategies/ | High | Should | completed | A3 |
| 19.4.4 | Refactor `cross_table.py` (900 lines) - split by metric category | None | src/metrics/cross_table.py | Medium | Could | completed | A3 |
| 19.4.5 | Refactor `validity_checks.py` (807 lines) - split by validation type | None | src/metrics/validity_checks.py | Medium | Could | completed | A3 |
| 19.4.6 | Refactor `evaluator.py` (767 lines) - extract execution logic | None | src/quivra/evaluator.py | Medium | Should | completed | A3 |
| 19.4.7 | Restore `builder`/`validate` logic in `cli/main.py` & fix tests | 19.4.1 | src/quivra/cli/main.py | Medium | Should | completed | A3 |

### 19.5: Code Duplication & Dead Code

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.5.1 | Remove duplicate `gap_detection` function (lines 178 & 326) | None | src/metrics/temporal.py | Low | Must | completed | A1 |
| 19.5.2 | Implement or remove empty `convergence.py` (0 lines) | None | src/metrics/convergence.py | Low | Must | completed | A1 |
| 19.5.3 | Complete stub implementations in `resources.py` (2 pass statements) | None | src/quivra/resources.py | Low | Should | completed | A1 |
| 19.5.4 | Complete stub implementations in `temporal.py` (2 pass statements) | None | src/metrics/temporal.py | Low | Should | completed | A1 |
| 19.5.5 | Complete TODO items in `validation/converter.py` (skipped/duration) | None | src/quivra/validation/converter.py | Low | Should | completed | A1 |
| 19.5.6 | Replace placeholder path in `infer/generator.py` with actual logic | None | src/quivra/infer/generator.py | Low | Should | completed | A1 |
| 19.5.7 | Implement pattern detection in `infer/engine.py` | None | src/quivra/infer/engine.py | Medium | Should | completed | A1 |

### 19.6: Configuration & Flags

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.6.1 | Clarify `BUILDER_AVAILABLE` flag purpose (currently True) | None | src/quivra/cli/main.py:242 | Low | Should | completed | A1 |
| 19.6.2 | Document all feature flags and their intended usage | 19.6.1 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A3 |

### 19.7: Error Handling & Logging

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.7.1 | Extend exception hierarchy for granular error handling | None | src/quivra/errors.py | Medium | Should | completed | A3 |
| 19.7.2 | Standardize logging across all modules | None | src/quivra/log.py | Medium | Should | completed | A3 |
| 19.7.3 | Add structured logging with correlation IDs | 19.7.2 | src/quivra/log.py | Medium | Could | completed | A1 |

### 19.8: Documentation Generation

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.8.1 | Configure mkdocs or sphinx for API documentation | None | pyproject.toml | Medium | Should | completed | A3 |
| 19.8.2 | Generate API docs from docstrings | 19.8.1 | docs/_build/ | Medium | Should | completed | A1 |
| 19.8.3 | Add docstrings to undocumented public APIs | 19.8.2 | src/quivra/ | Medium | Should | completed | A1 |

### 19.9: Dependency Management

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.9.1 | Pin Polars version range more precisely (currently >=1.29) | None | pyproject.toml | Low | Should | completed | A1 |
| 19.9.2 | Audit and document all optional dependency groups | None | pyproject.toml | Low | Should | completed | A1 |
| 19.9.3 | Add version ceiling to prevent breaking changes | 19.9.1 | pyproject.toml | Low | Could | completed | A1 |

### 19.10: Missing Metrics (Industry Standard)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.10.1 | Implement `column_entropy` metric (Shannon entropy) | None | src/metrics/stats.py | Medium | Should | completed | A1 |
| 19.10.2 | Implement `column_skewness` metric (distribution skew) | None | src/metrics/stats.py | Medium | Should | completed | A1 |
| 19.10.3 | Implement `column_kurtosis` metric (tail behavior) | None | src/metrics/stats.py | Medium | Should | completed | A1 |
| 19.10.4 | Implement `freshness_check` metric (data staleness) | None | src/metrics/temporal.py | Medium | Should | completed | A3 |
| 19.10.5 | Implement `volume_anomaly` metric (row count deviation) | None | src/metrics/stability_checks.py | Medium | Could | completed | A3 |
| 19.10.6 | Implement `schema_drift` metric (detect column changes) | None | src/metrics/schema_checks.py | Medium | Should | completed | A3 |
| 19.10.7 | Implement `distribution_shift` metric (KS-test/PSI) | None | src/metrics/stats.py | High | Could | completed | A1 |
| 19.10.8 | Implement `join_key_uniqueness` metric (pre-join validation) | None | src/metrics/cross_table.py | Low | Could | completed | A3 |
| 19.10.9 | Implement `cardinality_ratio` metric (FK:PK ratio) | None | src/metrics/cross_table.py | Low | Could | completed | A3 |

### 19.11: Orchestration Integrations

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.11.1 | Create Airflow operator example | None | examples/ or packages/ | Medium | Should | completed | A3 |
| 19.11.2 | Create Dagster asset integration example | None | examples/ | Medium | Should | completed | A3 |
| 19.11.3 | Create Prefect task wrapper example | None | examples/ | Medium | Could | completed | A3 |
| 19.11.4 | Document Kubernetes/Docker deployment patterns | None | docs/DEPLOYMENT.md | Low | Should | completed | A1 |

### 19.12: Output & Notification Plugins

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.12.1 | Add Slack webhook output plugin | None | src/quivra/output/ | Medium | Should | completed | A3 |
| 19.12.2 | Add Microsoft Teams webhook output plugin | None | src/quivra/output/ | Medium | Could | completed | A3 |
| 19.12.3 | Add email notification output plugin | None | src/quivra/output/ | Medium | Could | completed | A3 |

### 19.13: IDE & Developer Tooling

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.13.1 | Create JSON Schema for YAML config IntelliSense | None | docs/ or .vscode/ | Medium | Should | completed | A3 |
| 19.13.2 | Add Jupyter `_repr_html_` methods for notebook integration | None | src/quivra/results.py | Low | Could | completed | A3 |
| 19.13.3 | Create DEVELOPMENT.md with setup instructions | None | docs/DEVELOPMENT.md | Low | Should | completed | A1 |

### 19.14: API Stability & Typing

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.14.1 | Create stable `quivra.stable` API module | None | src/quivra/stable.py | Medium | Should | completed | A3 |
| 19.14.2 | Add comprehensive type stubs (.pyi files) | None | src/quivra/ | Medium | Could | completed | A1 |
| 19.14.3 | Document API versioning strategy | None | docs/ | Low | Should | completed | A1 |
| 19.14.4 | Reduce `__all__` exports to public APIs only | None | src/quivra/__init__.py | Low | Should | completed | A1 |

### 19.15: Plugin System Improvements

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.15.1 | Add plugin test fixtures (`quivra.testing` module) | None | src/quivra/testing/ | Medium | Should | completed | A3 |
| 19.15.2 | Add API versioning to plugin entry points | None | pyproject.toml | Low | Could | completed | A3 |
| 19.15.3 | Create plugin template generator (`quivra create-plugin`) | None | src/quivra/cli/ | Medium | Could | completed | A3 |
| 19.15.4 | Document community plugins in PLUGINS.md | None | docs/PLUGINS.md | Low | Should | completed | A1 |

### 19.16: Configuration Enhancements

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.16.1 | Add config inheritance/includes support | None | src/quivra/config/ | High | Could | not-started | |
| 19.16.2 | Add remote config loading (S3, HTTP URLs) | None | src/quivra/config/ | Medium | Could | not-started | |
| 19.16.3 | Add `--validate-config` dry-run CLI mode | None | src/quivra/cli/ | Low | Should | completed | A1 |

### 19.17: Observability & Monitoring

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.17.1 | Add OpenTelemetry integration for tracing | None | src/quivra/ | High | Could | not-started | |
| 19.17.2 | Add Prometheus metrics endpoint | None | src/quivra/ | Medium | Could | not-started | |
| 19.17.3 | Add per-metric timing in results output | None | src/quivra/evaluator.py | Low | Should | completed | A1 |
| 19.17.4 | Implement memory usage tracking | None | src/quivra/ | Medium | Could | not-started | |
| 19.17.5 | Add request/correlation IDs for distributed tracing | None | src/quivra/log.py | Medium | Could | not-started | |

### 19.18: Test Improvements

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.18.1 | Add more E2E tests for CLI subcommands | None | tests/e2e/ | Medium | Should | completed | A3 |
| 19.18.2 | Fix column naming inconsistency (`analysis_task` vs `task_name`) | None | src/quivra/ | Medium | Must | completed | A1 |
| 19.18.3 | Create test fixtures for common scenarios | None | tests/conftest.py | Low | Should | completed | A1 |
| 19.18.4 | Add mutation testing with `mutmut` | None | pyproject.toml | Medium | Could | not-started | |

### 19.19: Missing Features

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 19.19.1 | Add historical result tracking (SQLite storage) | None | src/quivra/history/ | High | Could | not-started | |
| 19.19.2 | Add data catalog integration (OpenMetadata) | None | src/quivra/catalog/ | High | Could | not-started | |
| 19.19.3 | Add web dashboard (Streamlit or similar) | None | quivra-dashboard/ | High | Could | not-started | |

---

## Phase 20: Release 0.3.0 Preparation & Housekeeping

### 20.1: Repository & Environment Cleanup

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 20.1.1 | Clean git repo from secrets, bad indexes, and large artifacts | None | .gitattributes, BFG Repo-Cleaner | Medium | Must | completed | A1 |
| 20.1.2 | Ensure root folder only contains standard project files (clean clutter) | None | Root directory listing | Low | Must | completed | A1 |
| 20.1.3 | Update .gitignore to include all temp folders and generated artifacts | None | .gitignore | Low | Must | completed | A1 |
| 20.1.4 | Aggressively trim/clean content in `docs/archive/` folder | None | docs/archive/ | Low | Should | completed | A1 |
| 20.1.5 | Ensure `.devcontainer` is a fully reproducible development environment | None | .devcontainer/devcontainer.json | Medium | Must | completed | A1 |

### 20.2: Documentation & Features

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 20.2.1 | Ensure all user-facing docs are up-to-date with 0.3.0 changes | None | docs/ | Medium | Must | completed | A1 |
| 20.2.2 | Create comprehensive Feature List | 20.2.1 | docs/FEATURES.md | Medium | Must | completed | A1 |
| 20.2.3 | Ensure examples exist for each major feature | 20.2.2 | examples/ | Medium | Must | completed | A1 |
| 20.2.4 | Update Architecture Decision Records (ADRs) | None | docs/ADR/ | Low | Should | completed | A3 |

### 20.3: Release Packaging

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 20.3.1 | Recreate CHANGELOG.md based on Task Tracker completion | 20.2.1 | CHANGELOG.md | Low | Must | completed | A1 |
| 20.3.2 | Upload release candidate to TestPyPI | 20.3.1 | pyproject.toml | Low | Must | completed | A2 |
| 20.3.3 | **Bump version number to 0.3.0** (AFTER all Must/Should tasks) | All Must/Should | pyproject.toml, src/quivra/__init__.py | Low | Must | completed | A2 |

---

## Phase 21: Production Readiness & Extensibility (v0.4+)

### 21.1: Documentation - API Reference

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.1.1 | Research Sphinx vs MkDocs for API docs generation | None | Research task | Low | Should | completed | A1 |
| 21.1.2 | Set up auto-generated API reference from docstrings | 21.1.1 | docs/api/ | Medium | Should | not-started | |
| 21.1.3 | Add comprehensive docstrings to all public API functions | 21.1.2 | src/quivra/api.py | Medium | Should | not-started | |
| 21.1.4 | Generate and publish API docs (ReadTheDocs or GitHub Pages) | 21.1.3 | CI integration | Medium | Should | not-started | |
| 21.1.5 | Add usage examples in docstrings for key functions | 21.1.3 | src/quivra/ | Low | Should | not-started | |

### 21.2: Testing Infrastructure - Property-Based Testing

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.2.1 | **Research:** Property-based testing best practices for data validation | None | Hypothesis docs, research | Medium | Must | completed | A2 |
| 21.2.2 | Document property testing strategy (invariants, generators, shrinking) | 21.2.1 | docs/ADR/0030-property-testing.md | Low | Should | completed | A2 |
| 21.2.3 | Create Hypothesis strategies for generating test DataFrames | 21.2.1 | tests/conftest.py | Medium | Should | completed | A2 |
| 21.2.4 | Create Hypothesis strategies for generating valid configs | 21.2.3 | tests/conftest.py | Medium | Should | completed | A2 |
| 21.2.5 | Add property tests for null-handling metrics (nulls anywhere shouldn't crash) | 21.2.3 | tests/property/ | Medium | Should | completed | A2 |
| 21.2.6 | Add property tests for numeric metrics (edge cases: inf, nan, very large) | 21.2.3 | tests/property/ | Medium | Should | not-started | |
| 21.2.7 | Add property tests for string metrics (unicode, empty, very long) | 21.2.3 | tests/property/ | Medium | Should | not-started | |
| 21.2.8 | Add property tests for temporal metrics (edge dates, timezones) | 21.2.3 | tests/property/ | Medium | Should | not-started | |
| 21.2.9 | Add property tests: metric output types are always consistent | 21.2.3 | tests/property/ | Low | Should | not-started | |
| 21.2.10 | Integrate property tests into CI (with reasonable iteration limits) | 21.2.5 | .github/workflows/ci.yml | Low | Should | not-started | |

### 21.3: Observability - Extensible Logging & Telemetry

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.3.1 | Design `LogHandler` protocol for pluggable log backends | None | src/quivra/observability/ | Medium | Should | completed | A3 |
| 21.3.2 | Implement `StructuredJsonLogHandler` (JSON lines output) | 21.3.1 | src/quivra/observability/json_log.py | Medium | Should | completed | A3 |
| 21.3.3 | Add `--log-format` CLI flag (text, json) | 21.3.2 | src/quivra/cli/main.py | Low | Should | completed | A3 |
| 21.3.4 | Add config option `runtime.logging.format` | 21.3.2 | src/quivra/config/models.py | Low | Should | completed | A3 |
| 21.3.5 | Design `TelemetryProvider` protocol for metrics export | None | src/quivra/observability/ | Medium | Should | not-started | |
| 21.3.6 | Implement `OpenTelemetryProvider` (spans, metrics) | 21.3.5 | src/quivra/observability/otel.py | High | Could | not-started | |
| 21.3.7 | Implement `StatsDProvider` for simple metrics push | 21.3.5 | src/quivra/observability/statsd.py | Medium | Could | not-started | |
| 21.3.8 | Add timing instrumentation to pipeline executor | 21.3.5 | src/quivra/pipeline_executor.py | Medium | Should | not-started | |
| 21.3.9 | Document observability setup (logging, telemetry) | 21.3.6 | docs/OBSERVABILITY.md | Low | Should | not-started | |

### 21.4: Result Caching & Deduplication

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.4.1 | Design partition-aware caching strategy (hash data + config) | None | Research/ADR | Medium | Should | not-started | |
| 21.4.2 | Implement content-hash computation for data sources | 21.4.1 | src/quivra/cache/ | Medium | Should | not-started | |
| 21.4.3 | Implement result cache storage (local SQLite or file-based) | 21.4.2 | src/quivra/cache/ | Medium | Should | not-started | |
| 21.4.4 | Add `--cache` / `--no-cache` CLI flags | 21.4.3 | src/quivra/cli/main.py | Low | Should | not-started | |
| 21.4.5 | Add cache invalidation on config change | 21.4.3 | src/quivra/cache/ | Medium | Should | not-started | |
| 21.4.6 | Add cache TTL configuration | 21.4.3 | src/quivra/config/models.py | Low | Could | not-started | |
| 21.4.7 | Document caching behavior and limitations | 21.4.4 | docs/PERFORMANCE.md | Low | Should | not-started | |

### 21.5: Output Plugins - Notifications & Storage

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.5.1 | Implement Slack webhook output plugin | None | src/quivra/output/slack.py | Medium | Should | not-started | |
| 21.5.2 | Implement Microsoft Teams webhook output plugin | None | src/quivra/output/teams.py | Medium | Could | completed | A3 |
| 21.5.3 | Implement S3 result storage output plugin | None | src/quivra/output/s3.py | Medium | Should | not-started | |
| 21.5.4 | Implement GCS result storage output plugin | None | src/quivra/output/gcs.py | Medium | Could | not-started | |
| 21.5.5 | Implement email report output plugin (SMTP) | None | src/quivra/output/email.py | Medium | Could | completed | A2 |
| 21.5.6 | Implement DataDog metrics push output plugin | None | src/quivra/output/datadog.py | Medium | Could | not-started | |
| 21.5.7 | Implement Prometheus pushgateway output plugin | None | src/quivra/output/prometheus.py | Medium | Could | not-started | |
| 21.5.8 | Document all output plugins with examples | 21.5.1 | docs/CUSTOM_OUTPUTS.md | Low | Should | not-started | |

### 21.6: CLI UX Improvements

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.6.1 | Implement `quivra init` - interactive config scaffolding | None | src/quivra/cli/init.py | Medium | Should | completed | A1 |
| 21.6.2 | Add schema inference to `quivra init` (suggest checks based on data) | 21.6.1 | src/quivra/cli/init.py | High | Could | not-started | |
| 21.6.3 | Implement `quivra doctor` - diagnose setup issues | None | src/quivra/cli/doctor.py | Medium | Should | in-progress | A1 |
| 21.6.4 | Add Rich progress bars for long-running validations | None | src/quivra/progress/ | Medium | Should | not-started | |
| 21.6.5 | Show ETA and task counts during execution | 21.6.4 | src/quivra/progress/ | Low | Should | not-started | |
| 21.6.6 | Add `--quiet` mode (suppress progress, only show results) | 21.6.4 | src/quivra/cli/main.py | Low | Should | in-progress | A1 |
| 21.6.7 | Add `--verbose` / `-v` levels for debug output | None | src/quivra/cli/main.py | Low | Should | completed | A1 |
| 21.6.8 | Colorize pass/fail in terminal output | None | src/quivra/cli/main.py | Low | Should | completed | A1 |

### 21.7: Additional Data Sources

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.7.1 | Create `quivra[gsheets]` optional dependency | None | pyproject.toml | Low | Could | completed | A1 |
| 21.7.2 | Implement Google Sheets loader (via gspread or similar) | 21.7.1 | src/quivra/ingest/gsheets.py | Medium | Could | not-started | |
| 21.7.3 | Document Google Sheets authentication setup | 21.7.2 | docs/CONFIG_REFERENCE.md | Low | Could | not-started | |
| 21.7.4 | Create `quivra[snowflake]` optional dependency | None | pyproject.toml | Low | Could | completed | A1 |
| 21.7.5 | Implement Snowflake direct query loader | 21.7.4 | src/quivra/ingest/snowflake.py | High | Could | not-started | |
| 21.7.6 | Document Snowflake connection setup | 21.7.5 | docs/CONFIG_REFERENCE.md | Low | Could | not-started | |
| 21.7.7 | Create `quivra[bigquery]` optional dependency | None | pyproject.toml | Low | Could | completed | A1 |
| 21.7.8 | Implement BigQuery direct query loader | 21.7.7 | src/quivra/ingest/bigquery.py | High | Could | not-started | |
| 21.7.9 | Document BigQuery authentication setup | 21.7.8 | docs/CONFIG_REFERENCE.md | Low | Could | not-started | |
| 21.7.10 | Create `quivra[duckdb]` optional dependency | None | pyproject.toml | Low | Should | completed | A1 |
| 21.7.11 | Implement DuckDB file loader (`.duckdb`, `.db`) | 21.7.10 | src/quivra/ingest/duckdb.py | Medium | Should | completed | A3 |
| 21.7.12 | Document DuckDB usage | 21.7.11 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A3 |

### 21.8: User Metadata in Output

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.8.1 | Add `metadata` section to RootConfig schema | None | src/quivra/config/models.py | Low | Should | completed | A1 |
| 21.8.2 | Pass user metadata through pipeline to results | 21.8.1 | src/quivra/pipeline_executor.py | Medium | Should | not-started | |
| 21.8.3 | Include metadata in JSON output format | 21.8.2 | src/quivra/cli/main.py | Low | Should | completed | A1 |
| 21.8.4 | Include metadata in YAML output format | 21.8.2 | src/quivra/validation/formatters.py | Low | Should | not-started | |
| 21.8.5 | Include metadata in JUnit XML output | 21.8.2 | src/quivra/output/junit.py | Low | Should | not-started | |
| 21.8.6 | Include metadata in Parquet stream output | 21.8.2 | src/quivra/cli/main.py | Low | Should | not-started | |
| 21.8.7 | Support environment variable interpolation in metadata | 21.8.1 | src/quivra/config/loader.py | Low | Should | not-started | |
| 21.8.8 | Document metadata feature with examples | 21.8.3 | docs/CONFIG_REFERENCE.md | Low | Should | not-started | |

### 21.9: Security & Credentials (Extensible)

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.9.1 | Design `SecretsProvider` protocol for credential backends | None | src/quivra/secrets/ | Medium | Should | not-started | |
| 21.9.2 | Implement `EnvVarSecretsProvider` (default, reads from env) | 21.9.1 | src/quivra/secrets/env.py | Low | Should | not-started | |
| 21.9.3 | Implement `AWSSecretsManagerProvider` | 21.9.1 | src/quivra/secrets/aws.py | Medium | Could | not-started | |
| 21.9.4 | Implement `HashiCorpVaultProvider` | 21.9.1 | src/quivra/secrets/vault.py | Medium | Could | not-started | |
| 21.9.5 | Implement `AzureKeyVaultProvider` | 21.9.1 | src/quivra/secrets/azure.py | Medium | Could | not-started | |
| 21.9.6 | Implement `GCPSecretManagerProvider` | 21.9.1 | src/quivra/secrets/gcp.py | Medium | Could | not-started | |
| 21.9.7 | Add config syntax for secret references (`$secret:name`) | 21.9.1 | src/quivra/config/loader.py | Medium | Should | not-started | |
| 21.9.8 | Document secrets provider setup and usage | 21.9.2 | docs/SECURITY.md | Low | Should | not-started | |

### 21.10: Release 0.4.0 Packaging

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 21.10.1 | **Create Release 0.4.0** (Bump version, tag, release) | All Phase 21 tasks | pyproject.toml | Low | Must | not-started | |

---

## Phase 22: Performance Optimization (Advanced)

### 22.1: Reduce Eager Materialization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.1.1 | Audit all `.collect()` calls in scopes/strategies.py | None | src/quivra/scopes/strategies.py | Low | Should | completed | A1 |
| 22.1.2 | Refactor GroupedColumnIterativeScope to batch group key collection | 22.1.1 | strategies.py:474 | Medium | Should | completed | A2 |
| 22.1.3 | Refactor SliceColumnIterativeScope to avoid per-group collect | 22.1.1 | strategies.py:636 | Medium | Should | completed | A2 |
| 22.1.4 | Refactor PartitionedScope to batch partition iteration | 22.1.1 | strategies.py:730 | Medium | Should | completed | A2 |
| 22.1.5 | Audit `.collect()` calls in scopes/helpers.py | None | src/quivra/scopes/helpers.py | Low | Should | completed | A1 |
| 22.1.6 | Add performance regression test for scope iteration | 22.1.2 | tests/unit/test_scope_perf.py | Medium | Should | completed | A1 |

### 22.2: Polars Query Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.2.1 | Document POLARS_MAX_THREADS environment variable | None | docs/PERFORMANCE.md | Low | Should | completed | A1 |
| 22.2.2 | Add --polars-threads CLI flag to control thread pool size | None | src/quivra/cli/main.py | Medium | Could | completed | A2 |
| 22.2.3 | Auto-reduce POLARS_MAX_THREADS when --workers > 1 | 22.2.2 | src/quivra/cli/main.py | Medium | Should | completed | A2 |
| 22.2.4 | Verify predicate_pushdown is enabled for all scan operations | None | src/quivra/ingest/ | Low | Should | completed | A1 |
| 22.2.5 | Verify projection_pushdown is enabled for all scan operations | None | src/quivra/ingest/ | Low | Should | completed | A1 |
| 22.2.6 | Add explain() output option for query plan debugging | None | src/quivra/cli/main.py | Medium | Could | not-started | |

### 22.3: Column Pruning at Scan Time

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.3.1 | Add `columns` parameter to CSV loader for early projection | None | src/quivra/ingest/csv.py | Low | Should | completed | A1 |
| 22.3.2 | Add `columns` parameter to Parquet loader for early projection | None | src/quivra/ingest/parquet.py | Low | Should | completed | A1 |
| 22.3.3 | Wire source `cols` config through to scan functions | 22.3.1, 22.3.2 | src/quivra/ingest/core.py | Medium | Should | completed | A1 |
| 22.3.4 | Add column pruning for JSON/JSONL loaders | None | src/quivra/ingest/json.py | Low | Could | completed | A1 |
| 22.3.5 | Add column pruning for Arrow/IPC loaders | None | src/quivra/ingest/arrow.py | Low | Could | completed | A1 |
| 22.3.6 | Benchmark column pruning impact on 10M row dataset | 22.3.3 | benchmarks/ | Medium | Should | completed | A1 |

### 22.4: Streaming Sink Support

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.4.1 | Implement sink_parquet() for streaming Parquet output | None | src/quivra/cli/main.py | Medium | Should | completed | A1 |
| 22.4.2 | Implement sink_csv() for streaming CSV output | None | src/quivra/output/ | Medium | Could | completed | A1 |
| 22.4.3 | Add --streaming-output flag to enable sink mode | 22.4.1 | src/quivra/cli/main.py | Low | Should | completed | A1 |
| 22.4.4 | Benchmark memory usage: collect+write vs sink | 22.4.1 | benchmarks/ | Medium | Should | completed | A1 |
| 22.4.5 | Document streaming sink usage and memory benefits | 22.4.3 | docs/PERFORMANCE.md | Low | Should | completed | A1 |

### 22.5: Metric Computation Batching

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.5.1 | Design metric batching strategy for compatible metrics | None | src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 22.5.2 | Identify batchable metrics (null_count, mean, min, max, std, etc.) | 22.5.1 | src/quivra/metrics/ | Low | Should | completed | A3 |
| 22.5.3 | Implement single-pass multi-metric evaluator | 22.5.2 | src/quivra/evaluator.py | High | Should | completed | A3 |
| 22.5.4 | Add --batch-metrics flag to enable/disable batching | 22.5.3 | src/quivra/cli/main.py | Low | Should | completed | A3 |
| 22.5.5 | Benchmark batched vs sequential metric evaluation | 22.5.3 | benchmarks/ | Medium | Should | completed | A3 |
| 22.5.6 | Document metric batching and performance gains | 22.5.3 | docs/PERFORMANCE.md | Low | Should | completed | A3 |

### 22.6: Profiling & Observability

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.6.1 | Add --profile-timing flag to output per-task timing | None | src/quivra/cli/main.py | Medium | Should | completed | A1 |
| 22.6.2 | Add per-metric timing to result output | 22.6.1 | src/quivra/evaluator.py | Medium | Should | completed | A1 |
| 22.6.3 | Add memory usage tracking per task | None | src/quivra/resources.py | Medium | Could | completed | A1 |
| 22.6.4 | Output timing summary table at end of run | 22.6.1 | src/quivra/cli/main.py | Low | Should | completed | A1 |
| 22.6.5 | Support cProfile/py-spy integration via --profile flag | None | src/quivra/cli/main.py | Medium | Could | completed | A1 |
| 22.6.6 | Document profiling workflow for performance debugging | 22.6.1 | docs/PERFORMANCE.md | Low | Should | completed | A1 |

### 22.7: Result Caching & Memoization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.7.1 | Design content-addressable result cache (hash config+data) | None | src/quivra/cache/ | High | Could | not-started | |
| 22.7.2 | Implement file-based result cache storage | 22.7.1 | src/quivra/cache/storage.py | Medium | Could | not-started | |
| 22.7.3 | Add --cache-results flag to enable result caching | 22.7.2 | src/quivra/cli/main.py | Low | Could | not-started | |
| 22.7.4 | Add cache invalidation on config/data change | 22.7.2 | src/quivra/cache/ | Medium | Could | not-started | |
| 22.7.5 | Add --cache-dir option for custom cache location | 22.7.3 | src/quivra/cli/main.py | Low | Could | not-started | |
| 22.7.6 | Benchmark cache hit performance gains | 22.7.3 | benchmarks/ | Medium | Could | not-started | |

### 22.8: Advanced Parallelization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.8.1 | Add per-column parallel metric evaluation | None | src/quivra/evaluator.py | High | Could | not-started | |
| 22.8.2 | Add per-partition parallel processing for scopes | None | src/quivra/scopes/strategies.py | High | Could | not-started | |
| 22.8.3 | Benchmark ProcessPoolExecutor vs ThreadPoolExecutor for IO-bound | None | benchmarks/ | Medium | Could | not-started | |
| 22.8.4 | Add async file loading for remote sources (S3, HTTP) | None | src/quivra/ingest/ | High | Could | not-started | |
| 22.8.5 | Document parallelization best practices | 22.8.1 | docs/PERFORMANCE.md | Low | Should | not-started | |

### 22.9: Sampling Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.9.1 | Optimize random sampling to avoid full materialization | None | src/quivra/sampling/sampler.py:53 | Medium | Should | completed | A1 |
| 22.9.2 | Implement lazy random sampling using reservoir sampling | 22.9.1 | src/quivra/sampling/sampler.py | High | Could | not-started | |
| 22.9.3 | Implement stratified sampling without full collect() | None | src/quivra/sampling/sampler.py:71 | High | Could | not-started | |
| 22.9.4 | Benchmark sampling strategies on 100M+ rows | 22.9.1 | benchmarks/ | Medium | Should | completed | A1 |

### 22.10: Schema & Type Inference Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.10.1 | Make infer_schema_length configurable via config/env | None | src/quivra/ingest/csv.py:28 | Low | Should | completed | A1 |
| 22.10.2 | Cache inferred schemas to avoid re-inference | 22.10.1 | src/quivra/schema_cache.py | Medium | Should | completed | A1 |
| 22.10.3 | Add --schema-cache-path CLI option | 22.10.2 | src/quivra/cli/main.py | Low | Could | done | A1 |

### 22.11: Logging Overhead Reduction

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.11.1 | Audit 91 logger.debug calls for hot-path overhead | None | src/quivra/ | Low | Should | completed | A1 |
| 22.11.2 | Add lazy log message formatting (avoid string interpolation) | 22.11.1 | src/quivra/ | Medium | Should | completed | A1 |
| 22.11.3 | Add --log-level CLI flag to reduce logging in benchmarks | None | src/quivra/cli/main.py | Low | Should | completed | A1 |

### 22.12: List/DataFrame Construction Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.12.1 | Audit .to_list() and .to_dicts() calls for necessity | None | src/quivra/ | Low | Should | completed | A1 |
| 22.12.2 | Replace list appends in loops with list comprehensions | None | src/quivra/ | Low | Should | completed | A1 |
| 22.12.3 | Avoid repeated .unique().collect() in scope iteration | None | src/quivra/scopes/strategies.py | Medium | Should | completed | A1 |

### 22.13: Memory Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.13.1 | Add rechunk() after heavy operations to optimize memory layout | None | src/quivra/ingest/ | Low | Could | completed | A1 |
| 22.13.2 | Implement explicit DataFrame release after processing | None | src/quivra/resources.py | Medium | Should | completed | A1 |
| 22.13.3 | Add memory usage reporting in benchmark output | None | benchmarks/ | Low | Should | completed | A1 |

### 22.14: Polars Streaming Engine

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.14.1 | Enable `streaming=True` in .collect() for large datasets | None | Polars 1.36+ feature | Medium | Should | completed | A2 |
| 22.14.2 | Add `--streaming` CLI flag for memory-constrained environments | 22.14.1 | src/quivra/cli/main.py | Low | Should | completed | A2 |
| 22.14.3 | Benchmark streaming vs eager collect on 100M+ rows | 22.14.1 | benchmarks/ | Medium | Should | completed | A2 |
| 22.14.4 | Document streaming mode usage and trade-offs | 22.14.1 | docs/PERFORMANCE.md | Low | Should | completed | A2 |

### 22.15: Query Plan Debugging

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.15.1 | Add `.explain()` output option for LazyFrame queries | None | src/quivra/cli/main.py | Low | Should | completed | A1 |
| 22.15.2 | Add `--explain` CLI flag to show query plan before execution | 22.15.1 | src/quivra/cli/main.py | Low | Should | completed | A1 |
| 22.15.3 | Add `--explain-optimized` to show optimized query plan | 22.15.1 | Uses lf.explain(optimized=True) | Low | Could | completed | A1 |
| 22.15.4 | Document query plan interpretation for debugging | 22.15.1 | docs/DEBUGGING.md | Low | Should | completed | A1 |

### 22.16: Multi-File Loading Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.16.1 | Support glob patterns in file paths (e.g., `data/*.parquet`) | None | src/quivra/ingest/core.py | Medium | Should | completed | A1 |
| 22.16.2 | Use `pl.scan_parquet()` with glob for single-scan multi-file | 22.16.1 | Polars native glob | Low | Should | completed | A1 |
| 22.16.3 | Use `pl.scan_csv()` with glob for multi-CSV loading | 22.16.1 | Polars native glob | Low | Should | completed | A1 |
| 22.16.4 | Add parallel file discovery for large directories | 22.16.1 | src/quivra/ingest/ | Medium | Could | not-started | |
| 22.16.5 | Benchmark glob loading vs sequential file loading | 22.16.1 | benchmarks/ | Low | Should | completed | A1 |

### 22.17: Output Write Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.17.1 | Replace write_parquet() with sink_parquet() for large outputs | None | src/quivra/cli/main.py:259 | Medium | Should | done | A1 |
| 22.17.2 | Replace write_csv() with sink_csv() where applicable | 22.17.1 | src/quivra/output/plugins.py | Medium | Could | done | A1 |
| 22.17.3 | Add row_group_size configuration for Parquet writes | None | src/quivra/output/ | Low | Could | done | A1 |
| 22.17.4 | Benchmark sink vs write for 10M+ result rows | 22.17.1 | benchmarks/ | Medium | Should | done | A1 |

### 22.18: Empty Check Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.18.1 | Replace `.limit(1).collect().is_empty()` with `.first().is_none()` | None | src/quivra/evaluator.py | Low | Should | completed | A1 |
| 22.18.2 | Audit all empty checks for unnecessary materialization | 22.18.1 | src/quivra/ | Low | Should | completed | A1 |
| 22.18.3 | Use `collect_schema()` instead of collect() for schema-only checks | None | src/quivra/ | Low | Should | completed | A1 |

### 22.19: Chunked Processing

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 22.19.1 | Implement chunked metric evaluation for very large tables | None | src/quivra/evaluator.py | High | Could | not-started | |
| 22.19.2 | Add `--chunk-size` CLI option for chunked processing | 22.19.1 | src/quivra/cli/main.py | Low | Could | not-started | |
| 22.19.3 | Implement result aggregation across chunks | 22.19.1 | src/quivra/evaluator.py | High | Could | not-started | |
| 22.19.4 | Document chunked processing for billion-row datasets | 22.19.1 | docs/PERFORMANCE.md | Low | Could | not-started | |

---

## Phase 23: Extensibility & Enterprise Features

**Goal**: Add high-value extensibility points and enterprise integrations that users are most likely to need in production environments.

### 23.1: Additional Output Destinations

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.1.1 | Implement S3 output target (write results directly to S3) | None | src/quivra/output/plugins.py | Medium | Should | completed | A1 |
| 23.1.2 | Implement Webhook/HTTP POST output target for CI integrations | None | src/quivra/output/plugins.py | Medium | Should | done | A1 |
| 23.1.3 | Implement Slack notification output (alerts on failures) | None | src/quivra/output/plugins.py | Medium | Could | completed | A2 |
| 23.1.4 | Implement email notification output (SMTP) | None | src/quivra/output/plugins.py | Medium | Could | not-started | |
| 23.1.5 | Add compression options for output files (gzip, zstd, snappy) | None | src/quivra/output/plugins.py | Low | Should | completed | A1 |
| 23.1.6 | Implement Delta Lake output target | None | src/quivra/output/ | Medium | Could | not-started | |

### 23.2: Additional Data Source Connectors

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.2.1 | Implement DuckDB connector (for analytics databases) | None | src/quivra/ingest/ | Medium | Should | completed | A1 |
| 23.2.2 | Implement BigQuery connector (via bigquery-python) | None | src/quivra/ingest/ | High | Could | not-started | |
| 23.2.3 | Implement Snowflake connector | None | src/quivra/ingest/ | High | Could | not-started | |
| 23.2.4 | Implement MotherDuck connector (cloud DuckDB) | 23.2.1 | src/quivra/ingest/ | Medium | Could | not-started | |
| 23.2.5 | Add glob pattern support for multi-file loading (e.g., `data/*.csv`) | None | src/quivra/ingest/core.py | Medium | Should | completed | A1 |
| 23.2.6 | Document all connectors with connection string examples | 23.2.1-23.2.4 | docs/CUSTOM_DATA_SOURCES.md | Low | Should | not-started | |

### 23.3: Scope Extensibility

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.3.1 | Create entry point `quivra.scopes` for custom scope plugins | None | src/quivra/scopes/ | Medium | Should | completed | A2 |
| 23.3.2 | Document how to create custom scopes | 23.3.1 | docs/PLUGINS.md | Low | Should | completed | A2 |
| 23.3.3 | Implement temporal scope (time-window based) via plugin | 23.3.1 | src/quivra/scopes/ | High | Could | not-started | |
| 23.3.4 | Implement cross-partition scope for distributed datasets | 23.3.1 | src/quivra/scopes/ | High | Could | not-started | |

### 23.4: Async & Concurrent Execution

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.4.1 | Add async support for remote data source loading | None | src/quivra/ingest/ | High | Could | not-started | |
| 23.4.2 | Implement async metric evaluation for I/O-bound metrics | 23.4.1 | src/quivra/evaluator.py | High | Could | not-started | |
| 23.4.3 | Add `--async` CLI flag for async pipeline execution | 23.4.1 | src/quivra/cli/main.py | Medium | Could | not-started | |
| 23.4.4 | Document async patterns and when to use them | 23.4.1 | docs/PERFORMANCE.md | Low | Could | not-started | |

### 23.5: Event Hooks & Middleware

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.5.1 | Implement pre-validation hook (transform data before metrics run) | None | src/quivra/pipeline_executor.py | Medium | Should | completed | A1 |
| 23.5.2 | Implement post-validation hook (enrich results after metrics) | None | src/quivra/pipeline_executor.py | Medium | Should | completed | A1 |
| 23.5.3 | Add on_error hook for custom error handling | None | src/quivra/pipeline_executor.py | Medium | Should | completed | A1 |
| 23.5.4 | Add on_threshold_breach hook for alerting integrations | None | src/quivra/pipeline_executor.py | Medium | Should | completed | A1 |
| 23.5.5 | Document hook system with examples | 23.5.1-23.5.4 | docs/PLUGINS.md | Low | Should | completed | A1 |

### 23.6: Checkpoint & Resume

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.6.1 | Implement checkpoint saving for long-running pipelines | None | src/quivra/ | High | Could | not-started | |
| 23.6.2 | Implement resume from checkpoint functionality | 23.6.1 | src/quivra/ | High | Could | not-started | |
| 23.6.3 | Add `--checkpoint-dir` CLI option | 23.6.1 | src/quivra/cli/main.py | Low | Could | not-started | |
| 23.6.4 | Document checkpoint/resume for large pipelines | 23.6.1 | docs/PERFORMANCE.md | Low | Could | not-started | |

### 23.7: Configuration Templates & Inheritance

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.7.1 | Implement config template system (reusable metric definitions) | None | src/quivra/config/ | Medium | Should | completed | A2 |
| 23.7.2 | Add `extends:` keyword for config inheritance | 23.7.1 | src/quivra/config/ | Medium | Should | completed | A2 |
| 23.7.3 | Support importing shared definitions from external files | 23.7.1 | src/quivra/config/ | Medium | Should | completed | A2 |
| 23.7.4 | Document config templating and reuse patterns | 23.7.1 | docs/CONFIG_REFERENCE.md | Low | Should | completed | A2 |

### 23.8: Filter Pushdown & Query Optimization

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.8.1 | Implement row filter configuration for data sources | None | src/quivra/config/models.py | Medium | Should | completed | A2 |
| 23.8.2 | Push row filters down to Parquet/CSV scan time | 23.8.1 | src/quivra/ingest/ | Medium | Should | completed | A2 |
| 23.8.3 | Add SQL WHERE clause support for database sources | None | src/quivra/ingest/db.py | Low | Should | completed | A2 |
| 23.8.4 | Implement column projection at scan time | None | src/quivra/ingest/ | Medium | Should | completed | A2 |
| 23.8.5 | Document filter pushdown benefits and usage | 23.8.1 | docs/PERFORMANCE.md | Low | Should | completed | A2 |

### 23.9: Result Caching & Persistence

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.9.1 | Implement result persistence to SQLite for trend analysis | None | src/quivra/ | Medium | Should | completed | A1 |
| 23.9.2 | Add historical trend queries (compare to last N runs) | 23.9.1 | src/quivra/ | Medium | Should | completed | A1 |
| 23.9.3 | Implement `--compare-to-baseline` flag | 23.9.1 | src/quivra/cli/main.py | Medium | Should | completed | A1 |
| 23.9.4 | Add Prometheus metrics export for monitoring | None | src/quivra/output/ | Medium | Could | not-started | |
| 23.9.5 | Document result persistence and trend analysis | 23.9.1 | docs/FEATURES.md | Low | Should | completed | A1 |

### 23.10: Entry Points Documentation

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 23.10.1 | Document all entry point groups (`quivra.metrics`, `quivra.outputs`, `quivra.ingest`) | None | docs/PLUGINS.md | Low | Should | completed | A1 |
| 23.10.2 | Create example plugin package with pyproject.toml template | None | examples/ | Low | Should | completed | A1 |
| 23.10.3 | Add plugin discovery debugging (`quivra plugins list`) | None | src/quivra/cli/ | Low | Should | completed | A1 |
| 23.10.4 | Test entry points work correctly with pip install | 23.10.2 | tests/integration/ | Medium | Should | not-started | |

---

## Phase 24: Pre-0.4.0 Release Preparation (Weeks 40-44)

### 24.1: Backward Compatibility Cleanup

**Objective**: Remove all deprecated features and aliases to prepare for clean v0.4.0 release

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 24.1.1 | Audit codebase for all deprecation warnings and deprecated features | None | src/, tests/, docs/plans/PLAN_deprecation_audit.md | Low | Must | completed | A4 |
| 24.1.2 | Remove deprecated view strategy names (`slice_column_iterative`, etc.) | 4.1.3, 10.2.6 | src/quivra/views/strategies.py | Low | Must | not-started | |
| 24.1.3 | Remove deprecated config v0.1 format support and migration code | 10.1.1 | src/quivra/config/ | Medium | Must | not-started | |
| 24.1.4 | Remove deprecated CLI flags and commands | 10.2.6 | src/quivra/cli/main.py | Low | Must | not-started | |
| 24.1.5 | Remove deprecated metric names and aliases | 10.3.5 | src/quivra/metrics/ | Low | Must | not-started | |
| 24.1.6 | Remove deprecated environment variable names | 2.1.1 | src/quivra/config/ | Low | Should | not-started | |
| 24.1.7 | Remove backward-compatible import paths (if any) | None | src/quivra/ | Low | Should | not-started | |
| 24.1.8 | Update all error messages to remove references to deprecated features | 24.1.2-24.1.7 | src/quivra/ | Medium | Must | not-started | |
| 24.1.9 | Create comprehensive BREAKING_CHANGES.md document for v0.4.0 | 24.1.2-24.1.7 | docs/BREAKING_CHANGES.md | Medium | Must | not-started | |
| 24.1.10 | Update CHANGELOG.md with all breaking changes for v0.4.0 | 24.1.9 | CHANGELOG.md | Low | Must | not-started | |
| 24.1.11 | Test that old configs fail with helpful migration messages | 24.1.3 | tests/integration/test_breaking_changes.py | Medium | Should | not-started | |
| 24.1.12 | Update migration guide for v0.3.0 → v0.4.0 upgrade path | 24.1.9 | docs/MIGRATION_GUIDE.md | Medium | Must | not-started | |
| 24.1.13 | Remove compatibility shims and polyfills | None | src/quivra/ | Low | Should | not-started | |

### 24.2: Protocol Extensions & Enterprise Storage

**Objective**: Document Polars' native cloud support; add extensibility for protocols Polars doesn't support (HDFS, SFTP, APIs, Kafka)

**Note**: Polars natively handles S3, GCS, Azure via fsspec. This phase focuses on:
1. Documenting what we get for free
2. Adding support for protocols Polars doesn't cover
3. Enterprise authentication patterns

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 24.2.1 | Audit and document Polars' native protocol support (S3, GCS, Azure, HTTP) | 1.2.1-1.2.6 | docs/STORAGE_PROTOCOLS.md | Low | Must | completed | A1 |
| 24.2.2 | Document S3 authentication methods (credentials, IAM roles, profiles) | 24.2.1 | docs/STORAGE_PROTOCOLS.md | Low | Must | completed | A1 |
| 24.2.3 | Document GCS authentication (service accounts, ADC, GOOGLE_APPLICATION_CREDENTIALS) | 24.2.1 | docs/STORAGE_PROTOCOLS.md | Low | Must | completed | A1 |
| 24.2.4 | Document Azure authentication (connection strings, service principals, managed identity) | 24.2.1 | docs/STORAGE_PROTOCOLS.md | Low | Must | completed | A1 |
| 24.2.5 | Create ADR for protocol extension architecture | 24.2.1 | docs/ADR/0025-protocol-extensions.md | Medium | Must | not-started | |
| 24.2.6 | Design protocol handler plugin interface for unsupported protocols | 24.2.5 | src/quivra/ingest/protocols.py | Medium | Must | not-started | |
| 24.2.7 | Add cloud-specific error detection and troubleshooting guidance | 24.2.1 | src/quivra/ingest/utils.py | Medium | Must | completed | A1 |
| 24.2.8 | Create example config for S3 sources with various auth methods | 24.2.2 | examples/storage/s3_example.yaml | Low | Must | not-started | |
| 24.2.9 | Create example config for GCS sources | 24.2.3 | examples/storage/gcs_example.yaml | Low | Must | not-started | |
| 24.2.10 | Create example config for Azure Blob sources | 24.2.4 | examples/storage/azure_example.yaml | Low | Must | not-started | |
| 24.2.11 | Test S3 access with mocked boto3/s3fs | 1.2.6 | tests/integration/test_s3.py | Medium | Must | not-started | |
| 24.2.12 | Test GCS access with mocked gcsfs | 24.2.9 | tests/integration/test_gcs.py | Medium | Must | not-started | |
| 24.2.13 | Test Azure Blob access with mocked adlfs | 24.2.10 | tests/integration/test_azure_blob.py | Medium | Must | not-started | |
| 24.2.14 | Implement HDFS protocol handler as example extension | 24.2.6 | examples/custom_protocols/hdfs_handler.py | High | Should | not-started | |
| 24.2.15 | Implement SFTP protocol handler as example extension | 24.2.6 | examples/custom_protocols/sftp_handler.py | High | Should | not-started | |
| 24.2.16 | Implement REST API data source adapter | 24.2.6 | examples/custom_protocols/rest_api_source.py | High | Should | not-started | |
| 24.2.17 | Document how to write custom protocol handlers | 24.2.6 | docs/CUSTOM_PROTOCOLS.md | Medium | Must | not-started | |
| 24.2.18 | Add optional `quivra[s3]` extras with `s3fs` for explicit S3 optimization | None | pyproject.toml | Low | Should | completed | A1 |
| 24.2.19 | Add optional `quivra[gcs]` extras with `gcsfs` for GCS support | None | pyproject.toml | Low | Should | completed | A1 |
| 24.2.20 | Add optional `quivra[azure]` extras with `adlfs` for Azure support | None | pyproject.toml | Low | Should | completed | A1 |
| 24.2.21 | Add optional `quivra[cloud]` extras bundle (s3fs + gcsfs + adlfs) | 24.2.18-24.2.20 | pyproject.toml | Low | Should | completed | A1 |
| 24.2.22 | Add optional `quivra[hdfs]` extras with `pyarrow[hdfs]` | 24.2.14 | pyproject.toml | Low | Could | not-started | |
| 24.2.23 | Add optional `quivra[sftp]` extras with `paramiko` | 24.2.15 | pyproject.toml | Low | Could | not-started | |
| 24.2.24 | Document MinIO and S3-compatible storage (via S3 protocol) | 24.2.2 | docs/STORAGE_PROTOCOLS.md | Low | Should | completed | A1 |
| 24.2.25 | Add environment variable reference for storage credentials | 24.2.1 | docs/ENV_REFERENCE.md | Low | Should | completed | A1 |
| 24.2.26 | Create troubleshooting guide for protocol access errors | 24.2.7 | docs/STORAGE_PROTOCOLS.md | Medium | Should | completed | A1 |
| 24.2.27 | Test error handling for missing credentials | 24.2.11-24.2.13 | tests/integration/test_protocol_errors.py | Medium | Should | not-started | |
| 24.2.28 | Test error handling for network failures | 24.2.11-24.2.13 | tests/integration/test_protocol_errors.py | Medium | Should | not-started | |
| 24.2.29 | Add protocol detection utility function | 24.2.1 | src/quivra/ingest/utils.py | Low | Should | completed | A1 |
| 24.2.30 | Design authentication middleware architecture | 24.2.6 | src/quivra/auth/ | Medium | Could | not-started | |
| 24.2.31 | Implement Kerberos authentication helper (enterprise) | 24.2.30 | src/quivra/auth/kerberos.py | High | Could | not-started | |
| 24.2.32 | Implement OAuth2 token management helper | 24.2.30 | src/quivra/auth/oauth.py | High | Could | not-started | |
| 24.2.33 | Create Kafka streaming source example | 24.2.6 | examples/custom_protocols/kafka_source.py | High | Could | not-started | |
| 24.2.34 | Document enterprise authentication patterns | 24.2.30 | docs/ENTERPRISE_AUTH.md | Medium | Could | not-started | |

### 24.3: Test Coverage & Issue Resolution

**Objective**: Achieve 90%+ test coverage and fix all issues found during coverage analysis

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 24.3.1 | Run comprehensive coverage analysis across all modules | 6.2.1 | pytest --cov --cov-report=html | Low | Must | not-started | |
| 24.3.2 | Identify and document all uncovered code paths | 24.3.1 | coverage report | Medium | Must | not-started | |
| 24.3.3 | Write tests for uncovered branches in config.py | 24.3.2 | tests/unit/test_config.py | Medium | Must | not-started | |
| 24.3.4 | Write tests for uncovered branches in ingest.py | 24.3.2 | tests/unit/test_ingest.py | Medium | Must | not-started | |
| 24.3.5 | Write tests for uncovered branches in evaluator.py | 24.3.2 | tests/unit/test_evaluator.py | Medium | Must | not-started | |
| 24.3.6 | Write tests for uncovered branches in validator.py | 24.3.2 | tests/unit/test_validator.py | Medium | Must | not-started | |
| 24.3.7 | Write tests for uncovered error handling paths | 24.3.2 | tests/unit/test_error_handling.py | High | Must | not-started | |
| 24.3.8 | Write tests for edge cases (empty files, single row, all nulls) | 24.3.2 | tests/unit/test_edge_cases.py | Medium | Must | not-started | |
| 24.3.9 | Add tests for CLI error conditions and validation | 24.3.2 | tests/unit/test_cli_errors.py | Medium | Should | not-started | |
| 24.3.10 | Add tests for all metric edge cases (division by zero, etc.) | 24.3.2 | tests/metrics/test_metrics_edge_cases.py | High | Should | not-started | |
| 24.3.11 | Add tests for concurrent execution scenarios | None | tests/integration/test_concurrency.py | High | Should | not-started | |
| 24.3.12 | Add tests for memory usage and leak detection | 7.2.1 | tests/integration/test_memory.py | High | Should | not-started | |
| 24.3.13 | Add tests for large file handling (>1GB) | 7.1.2 | tests/integration/test_large_files.py | Medium | Should | not-started | |
| 24.3.14 | Fix any bugs discovered during coverage testing | 24.3.2-24.3.13 | src/quivra/ | High | Must | not-started | |
| 24.3.15 | Add mutation testing with `mutmut` to verify test quality | 24.3.1 | tests/ | High | Could | not-started | |
| 24.3.16 | Document testing strategy and coverage requirements | 24.3.1 | docs/TESTING.md | Low | Should | not-started | |
| 24.3.17 | Set up coverage requirements in CI (fail if <90%) | 24.3.1 | .github/workflows/ci.yml | Low | Should | not-started | |
| 24.3.18 | Add coverage badge to README | 24.3.17 | README.md | Low | Should | not-started | |

### 24.4: Security Audit

**Objective**: Comprehensive security review and remediation before v0.4.0 release

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 24.4.1 | Run automated security scan with `bandit` | None | bandit -r src/ | Low | Must | not-started | |
| 24.4.2 | Run dependency vulnerability scan with `safety` | None | safety check | Low | Must | not-started | |
| 24.4.3 | Review and audit credential handling in all modules | None | src/quivra/auth/, src/quivra/ingest/ | High | Must | not-started | |
| 24.4.4 | Audit environment variable usage for sensitive data exposure | 2.1.1 | src/quivra/config/ | Medium | Must | not-started | |
| 24.4.5 | Review SQL query construction for injection vulnerabilities | 1.3.4 | src/quivra/ingest/db.py | High | Must | not-started | |
| 24.4.6 | Audit file path handling for traversal attacks | 1.1.1, 1.2.1 | src/quivra/ingest/ | High | Must | not-started | |
| 24.4.7 | Review YAML parsing for code injection risks | None | src/quivra/config/ | High | Must | not-started | |
| 24.4.8 | Audit custom metric loading for code injection | 3.2.1 | src/quivra/registry.py | High | Must | not-started | |
| 24.4.9 | Review logging for sensitive data leaks (passwords, tokens) | 2.3.1 | src/quivra/ | Medium | Must | not-started | |
| 24.4.10 | Audit error messages for information disclosure | 2.3.2 | src/quivra/cli/errors.py | Medium | Must | not-started | |
| 24.4.11 | Review network request handling for SSRF vulnerabilities | 1.2.3 | src/quivra/ingest/remote.py | High | Must | not-started | |
| 24.4.12 | Implement secrets redaction in logs and error output | 24.4.9 | src/quivra/logger.py | Medium | Must | not-started | |
| 24.4.13 | Add input validation for all user-provided config values | 2.2.2 | src/quivra/validator.py | High | Must | not-started | |
| 24.4.14 | Implement secure defaults for all configuration options | None | src/quivra/config/models.py | Medium | Must | not-started | |
| 24.4.15 | Add rate limiting for remote data source access | 1.2.3 | src/quivra/ingest/remote.py | Medium | Should | not-started | |
| 24.4.16 | Implement timeout protections for all I/O operations | None | src/quivra/ingest/ | Medium | Must | not-started | |
| 24.4.17 | Review and restrict file permissions for output files | 2.4.1 | src/quivra/cli/output.py | Low | Should | not-started | |
| 24.4.18 | Add content-type validation for remote files | 1.2.3 | src/quivra/ingest/remote.py | Medium | Should | not-started | |
| 24.4.19 | Implement size limits for file uploads/downloads | 1.2.3 | src/quivra/ingest/remote.py | Medium | Should | not-started | |
| 24.4.20 | Audit regex patterns for ReDoS vulnerabilities | 3.3.6 | src/metrics/validity_checks.py | Medium | Should | not-started | |
| 24.4.21 | Add supply chain security checks (SBOM generation) | None | tools/ | Low | Should | not-started | |
| 24.4.22 | Document security best practices for users | 24.4.3-24.4.20 | docs/SECURITY_BEST_PRACTICES.md | Medium | Must | not-started | |
| 24.4.23 | Create security policy and vulnerability disclosure process | X.8.1 | SECURITY.md | Low | Must | not-started | |
| 24.4.24 | Set up GitHub security advisories | None | GitHub repo settings | Low | Should | not-started | |
| 24.4.25 | Add security testing to CI pipeline | 24.4.1, 24.4.2 | .github/workflows/security.yml | Medium | Must | not-started | |
| 24.4.26 | Implement CSP headers for any web components | 16.4.1 | src/quivra/ | Low | Could | not-started | |
| 24.4.27 | Review authentication mechanisms for cloud providers | 24.2.5, 24.2.7 | src/quivra/auth/ | High | Must | not-started | |
| 24.4.28 | Add digital signature verification for plugins (future) | None | src/quivra/registry.py | High | Could | not-started | |
| 24.4.29 | Conduct penetration testing for API endpoints (if any) | 16.4.1 | tests/security/ | High | Could | not-started | |
| 24.4.30 | Create incident response plan | None | docs/INCIDENT_RESPONSE.md | Low | Should | not-started | |

### 24.5: Documentation Updates for v0.4.0

| ID | Description | Dependencies | Related Info | Complexity | Priority | Status | Owner |
|----|-------------|--------------|--------------|-----------|----------|--------|-------|
| 24.5.1 | Update all documentation for v0.4.0 breaking changes | 24.1.9 | docs/ | Medium | Must | not-started | |
| 24.5.2 | Update README with v0.4.0 features and changes | 24.1.10 | README.md | Low | Must | not-started | |
| 24.5.3 | Create v0.3.0 → v0.4.0 migration video/tutorial | 24.1.12 | docs/ | Medium | Should | not-started | |
| 24.5.4 | Update all example configs to v0.4.0 format | 24.1.3 | examples/ | Medium | Must | not-started | |
| 24.5.5 | Document new cloud provider support | 24.2.3 | docs/CLOUD_PROVIDERS.md | Medium | Must | not-started | |
| 24.5.6 | Update security documentation | 24.4.22 | docs/SECURITY_BEST_PRACTICES.md | Medium | Must | not-started | |
| 24.5.7 | Create v0.4.0 release notes | 24.1.10 | docs/RELEASE_NOTES_0.4.0.md | Medium | Must | not-started | |

---

## Summary Statistics (Final - Full Coverage)

### By Phase

| Phase | Total Tasks | Must | Should | Could | Won't |
|-------|------------|------|--------|-------|-------|
| **0: Foundation** | 13 | 8 | 4 | 0 | 0 |
| **1: Data Sources** | 95 | 26 | 50 | 19 | 0 |
| **2: Robustness** | 43 | 11 | 32 | 0 | 0 |
| **3: Metrics** | 37 | 4 | 30 | 3 | 0 |
| **4: Views** | 15 | 0 | 15 | 0 | 0 |
| **5: Documentation** | 37 | 2 | 35 | 0 | 0 |
| **6: Testing** | 42 | 6 | 32 | 4 | 0 |
| **7: Performance** | 18 | 0 | 8 | 10 | 0 |
| **8: Release** | 35 | 14 | 21 | 0 | 0 |
| **9: Code Audit** | 30 | 6 | 17 | 7 | 0 |
| **10: API Simplification** | 55 | 8 | 35 | 12 | 0 |
| **11: Extensibility** | 49 | 1 | 31 | 17 | 0 |
| **12: Package Splits** | 40 | 1 | 36 | 3 | 0 |
| **13: Cross-Table** | 10 | 2 | 6 | 2 | 0 |
| **14: Core Metrics** | 33 | 6 | 22 | 5 | 0 |
| **15: Scopes** | 6 | 1 | 4 | 1 | 0 |
| **16: DSL & Killer Features** | 108 | 8 | 77 | 23 | 0 |
| **17: Runtime Infrastructure** | 253 | 14 | 171 | 68 | 0 |
| **18: Documentation Audit** | 14 | 3 | 11 | 0 | 0 |
| **19: Audit Remediation** | 75 | 8 | 41 | 26 | 0 |
| **20: Release 0.3.0** | 10 | 6 | 4 | 0 | 0 |
| **21: Production Readiness** | 77 | 1 | 53 | 23 | 0 |
| **22: Performance Optimization** | 86 | 0 | 63 | 23 | 0 |
| **23: Extensibility & Enterprise** | 55 | 0 | 42 | 13 | 0 |
| **24: Pre-0.4.0 Release** | 100 | 51 | 35 | 14 | 0 |
| **X: Cross-Cutting** | 34 | 3 | 22 | 9 | 0 |
| **TOTAL** | **1360** | **184** | **914** | **282** | **0** |

### By Priority

| Priority | Count | Estimated Effort | Percentage |
|----------|-------|------------------|------------|
| **Must** | 184 | ~14% of roadmap | Critical path |
| **Should** | 914 | ~67% of roadmap | Important features |
| **Could** | 282 | ~21% of roadmap | Nice-to-haves |
| **Won't** | 0 | N/A | Out of scope |

### Task Distribution by Complexity

- **45% Low Complexity** (145 tasks): Quick wins, documentation, small refactors
- **43% Medium Complexity** (128 tasks): Core features, moderate refactors, integration
- **7% High Complexity** (22 tasks): Major features, architecture changes, complex tests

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
  - deferred: Postponed to future release (low priority or external dependencies)

- **Dependencies**: Task IDs that must complete before this task can begin (critical path)

- **Related Info**: Link to roadmap section, config file, code module, or test file
