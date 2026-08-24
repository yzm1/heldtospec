# Quivra v1.0 Roadmap: Historical Planning Snapshot

> **Archived:** This is the original planning document, not a statement of the
> current product or task status. For implemented behavior, use the current
> [feature matrix](../FEATURES.md), [configuration reference](../CONFIG_REFERENCE.md),
> and [quality standard](../QUALITY_STANDARD.md).
>
> **Document Version**: 1.2  
> **Last Updated**: 2026-01-01

---

## Executive Summary

**Goal**: Transform Quivra from a promising prototype (6.5/10) to a polished, production-ready tool (9-9.5/10) that data engineers trust for declarative data quality pipelines.

**Investment**: 8-10 weeks (solo developer) / 4-5 weeks (two developers)

**Key Deliverables**:
1. Parquet + remote URL support (S3/HTTP transparent)
2. Optional PostgreSQL connector via `quivra[db]`
3. Threshold-based quality gates with CI-friendly exit codes
4. 12+ new built-in metrics with parameterization support
5. `--validate` dry-run mode
6. 85%+ test coverage, published on PyPI

**What Won't Change**: Core philosophy of lightweight, Polars-based, YAML-driven pipelines.

---

## Target User & Journey

### User Profile: "Alex the Data Engineer"

- **Role**: Data engineer at mid-size company (50-500 employees)
- **Data Sources**: 
  - CSV/Parquet exports from internal systems (local + S3)
  - JSON from REST APIs (HTTP endpoints)
  - PostgreSQL databases (production replicas)
- **Pain Points**:
  - Writing custom Python for each data quality check
  - Inconsistent quality validation across pipelines
  - Late discovery of schema drift or null explosions
- **Goals**:
  - Declarative config that non-engineers can read
  - Fast feedback in CI/CD pipelines
  - Extensible when custom checks are needed

### User Journey (Current vs. Target)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ CURRENT STATE (v0.1.0)                                                      │
├─────────────────────────────────────────────────────────────────────────────┤
│ 1. Alex discovers Quivra via README                                         │
│ 2. Tries to install → works, but no PyPI                                   │
│ 3. Writes config.yaml → unclear what metrics exist                         │
│ 4. Runs pipeline → cryptic error on join key typo                          │
│ 5. Fixes config → runs, gets markdown output                               │
│ 6. Wants CI integration → no exit codes, no thresholds                     │
│ 7. Needs Parquet/S3 → not documented, unclear if supported                 │
│ 8. ❌ Abandons for Great Expectations (overkill but documented)            │
└─────────────────────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────────────────────┐
│ TARGET STATE (v0.2.0 Testing → v1.0.0 Production)                           │
├─────────────────────────────────────────────────────────────────────────────┤
│ 1. Alex discovers Quivra via README or Awesome Polars list                 │
│ 2. `pip install quivra` → installed in 5 seconds                           │
│ 3. `quivra --list-metrics` → sees all available metrics with docs          │
│ 4. `quivra --build-config` → interactive builder creates starter config    │
│ 5. `quivra --validate -c config.yaml` → catches typo with helpful message  │
│ 6. Runs pipeline → JSON output, exit code 0                                │
│ 7. Adds thresholds → exit code 3 when null% > 5, CI fails correctly        │
│ 8. Adds S3 parquet source → just changes path, works immediately           │
│ 9. Writes custom metric → 10 lines of Python, `@register` decorator        │
│ 10. ✅ Adopts Quivra for all data quality pipelines                        │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Design Principles

These principles guide all decisions in this roadmap:

| Principle | Meaning | Example |
|-----------|---------|---------|
| **Polars-Native** | Leverage Polars' strengths; don't fight them | Use `scan_*` for lazy loading, Arrow for interchange |
| **Config-First** | YAML is the primary interface; Python is for extensions | All behavior configurable without code changes |
| **Graceful Degradation** | Optional features fail gracefully when deps missing | `quivra[db]` import fails → clear error, not crash |
| **CI-Friendly** | Every run produces machine-readable output + exit code | JSON output, semantic exit codes |
| **Batteries Included, Removable** | Useful defaults, but nothing mandatory | Built-in metrics work; custom metrics easy to add |
| **Transparent I/O** | Data source complexity hidden from user | S3/HTTP "just works" via Polars, no Quivra config |

---

## Feature Prioritization (MoSCoW)

### Must Have (v0.2.0 Testing Release Blockers)
- [x] Fix all filename typos (Phase 0 complete)
- [x] Parquet support (Phase 1 complete)
- [x] URL/S3 transparency (documentation + minor code) (Phase 1 complete)
- [x] `--validate` / `--dry-run` mode (Phase 2 complete)
- [x] Semantic exit codes (Phase 2 complete)
- [x] JSON/CSV output formats (Phase 2 complete)
- [x] `--list-metrics` command (Phase 3 complete)
- [ ] 80%+ test coverage (Phase 6 in progress)
- [ ] PyPI publication (Phase 8 pending)
- [x] CI/CD pipeline (GitHub Actions) (Phase 0 complete)

### Should Have (v0.2.0 Release Features)
- [x] Environment variable substitution in config (Phase 2 complete)
- [x] Rich error messages with suggestions (Phase 2 complete)
- [x] Threshold-based quality gates (Phase 2 complete)
- [ ] Interactive builder (`--build-config`) (Phase 5 in progress)
- [x] 5+ new metrics (stddev, min, max, regex, range) (Phase 3 partial: stddev, min, max, median, cardinality, duplicate row count)
- [ ] Parameterized metrics (Phase 3 pending)

### Could Have (v1.1.0 Candidates)
- [ ] Database connector (`quivra[db]`)
- [ ] Transforms layer in config
- [ ] Schema drift detection metric
- [ ] MkDocs documentation site
- [ ] `MetricResult` standardized return type
- [ ] Streaming output for large results

### Won't Have (Explicit Non-Goals)
- GUI/Web Interface
- Scheduling/Orchestration
- Alerting/Notifications
- Data transformation (ETL)
- Multi-language SDKs
- Real-time streaming
- Metric history storage

---

## Architecture Overview

### Current Module Structure
```
src/quivra/
├── __init__.py          # Package exports
├── cli.py               # Entry point, arg parsing (389 LOC - needs split)
├── config.py            # Pydantic models for YAML config
├── dag.py               # Dataset building, joins
├── errors.py            # Exception hierarchy
├── evaluator.py         # Metric execution engine
├── ingest.py            # File loading (CSV, JSON)
├── log.py               # Logging configuration
├── metric_loader.py     # Dynamic metric discovery
├── registry.py          # @register decorator, metric storage
├── views.py             # Legacy view functions
├── view_strategies.py   # ViewStrategy ABC + implementations
├── capabilities.py      # ViewCapability enum
└── builder/             # EMPTY - interactive builder placeholder
```

### Target Module Structure (v0.2.0)
```
src/quivra/
├── __init__.py
├── cli/                     # SPLIT cli.py into submodule
│   ├── __init__.py          # main() entry point
│   ├── commands.py          # run, validate, list-metrics, build-config
│   ├── output.py            # Format handlers (md, json, csv, parquet)
│   └── errors.py            # Rich error formatting
├── config/                  # SPLIT config.py for growth
│   ├── __init__.py
│   ├── models.py            # Pydantic models
│   ├── loader.py            # YAML loading, env var substitution
│   └── validation.py        # Cross-field validation logic
├── core/
│   ├── dag.py
│   ├── evaluator.py
│   ├── registry.py
│   └── capabilities.py
├── ingest/                  # SPLIT for format handlers
│   ├── __init__.py
│   ├── csv.py
│   ├── json.py
│   ├── parquet.py           # NEW
│   └── remote.py            # NEW - URL detection, S3/HTTP handling
├── views/
│   ├── __init__.py
│   ├── strategies.py        # Renamed from view_strategies.py
│   └── legacy.py            # Old views.py for backward compat
├── builder/
│   ├── __init__.py
│   └── interactive.py       # NEW - questionary-based builder
├── errors.py
└── log.py

src/metrics/                 # Unchanged, but add new metrics
├── basic_stats.py           # Add: std, min, max, median
├── completeness.py
├── consistency_checks.py
├── validity_checks.py       # Add: regex_match, range_check, enum_check
├── ...
```

### Backward Compatibility Strategy

**Public API Surface** (stable, documented):
- `quivra.registry.register` decorator
- `quivra.config.RootConfig`, `DataSourceDefinition`, `AnalysisTask`
- `quivra.errors.*` exception classes
- CLI flags and YAML schema

**Internal API** (may change between minor versions):
- `quivra.evaluator` internals
- `quivra.ingest` loader functions
- `quivra.views` implementation details

**Config Migration**:
When breaking YAML schema changes occur:
1. Support old format with deprecation warning for 2 minor versions
2. Provide `quivra migrate-config old.yaml new.yaml` command
3. Document migration in CHANGELOG

---

## Risk Analysis

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Polars breaking API change | Medium | High | Pin `polars>=1.29,<2.0`, test on Polars nightly in CI |
| Scope creep delays v1.0 | High | Medium | Strict MoSCoW adherence, defer "Could Have" to v1.1 |
| Single maintainer burnout | Medium | High | Prioritize documentation for future contributors |
| S3/HTTP auth complexity | Low | Medium | Document that auth is user's responsibility (env vars) |
| `MetricResult` migration breaks custom metrics | Medium | Medium | Support raw returns + new format simultaneously |
| Performance regression | Low | Medium | Add benchmark suite, run in CI |
| Dependency conflicts (Pydantic v2, etc.) | Low | Low | Specify version ranges, test with `pip check` |

---

## Phase 0: Foundation Fixes (Week 1)

**Priority**: Critical — these block credibility and basic functionality.

### Acceptance Criteria
- [ ] All tests pass (`pytest tests/ -v` exits 0)
- [ ] `pip install -e ".[dev]"` works in fresh virtualenv
- [ ] GitHub Actions CI runs on every push/PR
- [ ] No typos in filenames or test data
- [ ] Builder references removed or functional

### 0.1 Fix Filename Typos

**Files to Rename**:
```bash
# Execute these commands:
mv tests/cli/__initi__.py tests/cli/__init__.py
mv tests/integration/__initi__.py tests/integration/__init__.py
mv tests/metrics/__initi__.py tests/metrics/__init__.py
mv tests/data/samaple_basic.csv tests/data/sample_basic.csv
```

**Verification**: `find tests -name "*initi*" -o -name "*samaple*"` returns empty.

### 0.2 Builder Decision: Remove for v0.2, Implement for v1.0

**Immediate Action** (v0.2): Remove dead code references.

```python
# In cli.py, replace the try/except block with:
BUILDER_AVAILABLE = False  # Planned for v1.0

# Remove --build-config from argparse until implemented
```

**v1.0 Action**: Implement `src/quivra/builder/interactive.py` (see Phase 5.4).

### 0.3 Developer Environment

**Create `Makefile`**:
```makefile
.PHONY: install-dev test lint typecheck clean all

install-dev:
	pip install -e ".[dev]"

test:
	pytest tests/ -v --tb=short

test-cov:
	pytest tests/ -v --cov=quivra --cov=metrics --cov-report=term-missing

lint:
	ruff check src/ tests/
	ruff format --check src/ tests/

format:
	ruff format src/ tests/

typecheck:
	mypy src/quivra/ --ignore-missing-imports

clean:
	rm -rf build/ dist/ *.egg-info .pytest_cache .mypy_cache .ruff_cache
	find . -name "__pycache__" -type d -exec rm -rf {} +

all: lint typecheck test
```

**Verify pyproject.toml dev extras**:
```toml
[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-mock",
    "pytest-cov>=4.0",
    "ruff>=0.4",
    "mypy>=1.10",
    "hypothesis>=6.100",  # Add for property testing
    "quivra[all]",
]
```

### 0.4 GitHub Actions CI

**Create `.github/workflows/ci.yml`**:
```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.10", "3.11", "3.12", "3.13"]
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Python ${{ matrix.python-version }}
        uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
      
      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -e ".[dev]"
      
      - name: Lint with ruff
        run: ruff check src/ tests/
      
      - name: Type check with mypy
        run: mypy src/quivra/ --ignore-missing-imports
      
      - name: Run tests with coverage
        run: pytest tests/ -v --cov=quivra --cov=metrics --cov-report=xml
      
      - name: Upload coverage
        uses: codecov/codecov-action@v4
        if: matrix.python-version == '3.12'
        with:
          files: coverage.xml

  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install ruff
      - run: ruff check src/ tests/
      - run: ruff format --check src/ tests/
```

### 0.5 Create CHANGELOG.md

```markdown
# Changelog

All notable changes to Quivra will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- GitHub Actions CI pipeline
- Makefile for common dev tasks

### Fixed
- Typos in test filenames (`__initi__.py` → `__init__.py`)
- Typo in test data file (`samaple_basic.csv` → `sample_basic.csv`)

### Changed
- Removed placeholder builder references (will return in v1.0)

## [0.1.0] - 2025-XX-XX

### Added
- Initial release
- YAML-based configuration for data quality pipelines
- Polars-powered lazy evaluation
- Built-in metrics: null percentage, uniqueness, mean, stability
- View strategies: column_global, grouped_column_iterative, etc.
- CLI interface with markdown output
```

---

## Phase 1: Data Source Expansion (Week 2-3)

**Goal**: Support the full spectrum of user data sources without bloating core.

### Acceptance Criteria
- [ ] `path: data.parquet` loads Parquet files correctly
- [ ] `path: s3://bucket/file.csv` works (with AWS env vars set)
- [ ] `path: https://example.com/data.parquet` works
- [ ] Clear error message when remote path fails (auth, network, etc.)
- [ ] Documentation covers all supported formats and remote protocols
- [ ] Tests exist for Parquet loading (local and mocked remote)

### 1.1 Native Parquet Support

**Rationale**: Parquet is the de-facto standard for columnar data. Polars has first-class support.

**Implementation**:

```python
# src/quivra/ingest.py - Add to _LOADERS dict

@functools.lru_cache(maxsize=_CACHE_SIZE)
def _read_parquet(path_str: str) -> pl.LazyFrame:
    """Reads a Parquet file lazily using Polars scan_parquet."""
    logger.debug(f"Reading Parquet: {path_str}")
    return pl.scan_parquet(path_str)

_LOADERS = {
    ".csv": _read_csv,
    ".json": None,  # JSON uses eager path (see _read_json_base)
    ".parquet": _read_parquet,
    ".pq": _read_parquet,
    ".parq": _read_parquet,
}
```

**Test Case**:
```python
# tests/unit/test_ingest_parquet.py
def test_load_parquet_file(tmp_path):
    """Verify Parquet files load correctly."""
    pq_path = tmp_path / "test.parquet"
    pl.DataFrame({"id": [1, 2, 3], "value": [10.0, 20.0, 30.0]}).write_parquet(pq_path)
    
    fs = FileSource(alias="test", path=str(pq_path))
    lf = load_file(fs)
    
    assert lf.collect_schema().names() == ["id", "value"]
    assert lf.collect().height == 3
```

### 1.2 Remote URL Support (S3/HTTP/GCS/Azure)

**Rationale**: Polars natively supports cloud URLs via `fsspec`. Quivra should transparently pass these through.

**Design Decision**: Quivra does NOT manage credentials. Users set environment variables or use cloud provider defaults.

**Implementation**:

```python
# src/quivra/ingest.py

_REMOTE_SCHEMES = ("s3://", "http://", "https://", "gs://", "gcs://", "az://", "abfs://", "abfss://")

def _is_remote_path(path: str) -> bool:
    """Check if path is a remote URL."""
    return path.startswith(_REMOTE_SCHEMES)

def _get_extension(path: str) -> str:
    """Extract file extension, handling query params in URLs."""
    # Remove query params: s3://bucket/file.csv?versionId=123 → .csv
    clean_path = path.split("?")[0].split("#")[0]
    return pathlib.Path(clean_path).suffix.lower()

def load_file(fs: FileSource) -> pl.LazyFrame:
    """Load a file from local path or remote URL."""
    path_str = fs.path
    
    if not path_str:
        raise ConfigError(f"FileSource '{fs.alias}' has no path specified")
    
    ext = _get_extension(path_str)
    
    # Route to appropriate loader
    if ext in (".parquet", ".pq", ".parq"):
        try:
            lf = pl.scan_parquet(path_str)
        except Exception as e:
            raise DataIngestError(f"Failed to read Parquet from '{path_str}': {e}") from e
    elif ext == ".csv":
        try:
            lf = pl.scan_csv(path_str, infer_schema_length=1000)
        except Exception as e:
            raise DataIngestError(f"Failed to read CSV from '{path_str}': {e}") from e
    elif ext == ".json":
        if _is_remote_path(path_str):
            # Remote JSON requires eager read
            try:
                lf = pl.read_json(path_str).lazy()
            except Exception as e:
                raise DataIngestError(f"Failed to read JSON from '{path_str}': {e}") from e
        else:
            # Local JSON uses existing path
            lf = _read_json_base(path_str).lazy()
    else:
        raise ConfigError(
            f"Unsupported file extension '{ext}' for '{path_str}'. "
            f"Supported: .csv, .json, .parquet, .pq"
        )
    
    # Apply column selection, rename, row_query, etc. (existing logic)
    # ...
    
    return lf
```

**Documentation** (add to README):
```markdown
## Supported Data Sources

### File Formats
| Format | Extensions | Notes |
|--------|------------|-------|
| CSV | `.csv` | Auto-infers schema from first 1000 rows |
| JSON | `.json` | Supports nested structures via `data_path` |
| Parquet | `.parquet`, `.pq`, `.parq` | Recommended for large datasets |

### Remote Sources

Quivra supports remote files via Polars' native cloud integration:

| Protocol | Example | Auth |
|----------|---------|------|
| S3 | `s3://bucket/path/file.parquet` | AWS env vars or IAM role |
| HTTP(S) | `https://example.com/data.csv` | None or Basic Auth in URL |
| GCS | `gs://bucket/path/file.parquet` | `GOOGLE_APPLICATION_CREDENTIALS` |
| Azure | `az://container/path/file.parquet` | Azure env vars |

**Example Config**:
```yaml
data_sources:
  - name: multi_source
    files:
      - alias: local_csv
        path: data/local.csv
      - alias: s3_parquet
        path: s3://my-bucket/analytics/metrics.parquet
      - alias: public_http
        path: https://data.example.com/public/reference.csv
```

**Authentication**: Set credentials before running Quivra.
```bash
# AWS S3
export AWS_ACCESS_KEY_ID=AKIA...
export AWS_SECRET_ACCESS_KEY=...
export AWS_REGION=us-east-1

# GCS
export GOOGLE_APPLICATION_CREDENTIALS=/path/to/credentials.json

# Azure
export AZURE_STORAGE_ACCOUNT_NAME=...
export AZURE_STORAGE_ACCOUNT_KEY=...
```
```

### 1.3 Database Connector (v1.1 - Deferred)

**Rationale**: Adds complexity and dependencies. Defer to v1.1 based on user demand.

**Design** (for future reference):

```yaml
# v1.1 planned syntax
data_sources:
  - name: postgres_data
    files:
      - alias: users
        db:
          connection: ${DATABASE_URL}
          query: "SELECT id, email, created_at FROM users WHERE active"
          # Optional: partition for parallel reads
          partition_on: id
          partition_num: 4
```

**Implementation Plan**:
- Add `quivra[db]` extra with `connectorx>=0.3`
- New `db_source.py` module (lazy import)
- Extend `FileSource` with optional `db` field
- Validate mutual exclusivity: `path` XOR `db`

---

## Phase 2: Robustness & Developer Experience (Week 3-4)

**Goal**: Make Quivra trustworthy for CI/CD integration and pleasant for daily use.

### Acceptance Criteria
- [ ] `quivra --validate -c config.yaml` exits 0/1 without running metrics
- [ ] `quivra -c config.yaml --format json` outputs valid JSON
- [ ] Exit codes: 0=success, 1=config error, 2=data error, 3=threshold violation
- [ ] `${ENV_VAR}` in config paths gets substituted
- [ ] Errors show context and suggestions (not just stack traces)
- [ ] Thresholds in config can fail the pipeline

### 2.1 Environment Variable Substitution

**Rationale**: Users need secrets (DB passwords, S3 paths) without hardcoding in version control.

**Syntax**: `${VAR_NAME}` or `$VAR_NAME` anywhere in config values.

**Implementation**:
```python
# src/quivra/config/loader.py (new file)

import os
import re
from ..errors import ConfigError

_ENV_VAR_PATTERN = re.compile(r'\$\{([^}]+)\}|\$([A-Za-z_][A-Za-z0-9_]*)')

def substitute_env_vars(value: str, strict: bool = True) -> str:
    """
    Replace ${VAR} or $VAR with environment variable values.
    
    Args:
        value: String potentially containing env var references
        strict: If True, raise on missing vars. If False, leave unreplaced.
    
    Returns:
        String with env vars substituted
    
    Raises:
        ConfigError: If strict=True and env var is not set
    """
    def replacer(match: re.Match) -> str:
        var_name = match.group(1) or match.group(2)
        env_value = os.environ.get(var_name)
        if env_value is None:
            if strict:
                raise ConfigError(
                    f"Environment variable '{var_name}' is not set. "
                    f"Set it with: export {var_name}=..."
                )
            return match.group(0)  # Leave unreplaced
        return env_value
    
    return _ENV_VAR_PATTERN.sub(replacer, value)

def substitute_in_config(data: dict) -> dict:
    """Recursively substitute env vars in all string values."""
    if isinstance(data, dict):
        return {k: substitute_in_config(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [substitute_in_config(item) for item in data]
    elif isinstance(data, str):
        return substitute_env_vars(data)
    return data
```

**Usage in YAML**:
```yaml
data_sources:
  - name: production
    files:
      - alias: metrics
        path: ${DATA_PATH}/metrics.parquet  # Expands to /data/prod/metrics.parquet
      - alias: users
        path: s3://${S3_BUCKET}/users.csv   # Expands bucket name
```

**Test Case**:
```python
def test_env_var_substitution(monkeypatch):
    monkeypatch.setenv("MY_PATH", "/data/test")
    assert substitute_env_vars("${MY_PATH}/file.csv") == "/data/test/file.csv"
    
def test_env_var_missing_strict():
    with pytest.raises(ConfigError, match="MISSING_VAR"):
        substitute_env_vars("${MISSING_VAR}/file.csv", strict=True)
```

### 2.2 Validation Mode (`--validate` / `--dry-run`)

**Rationale**: Fail fast on config errors before expensive data loading.

**CLI**:
```bash
quivra --validate -c config.yaml      # Validate only
quivra --dry-run -c config.yaml       # Alias
quivra -c config.yaml                 # Normal run (existing behavior)
```

**What Gets Validated**:
1. ✅ YAML syntax and Pydantic model validation
2. ✅ File existence (local files only; remote URLs check syntax not reachability)
3. ✅ Schema inference (load first 100 rows)
4. ✅ Join key existence in schemas
5. ✅ Metric existence in registry
6. ✅ Metric capability compatibility with view strategies
7. ✅ Env var substitution (all vars must be set)

**Implementation**:
```python
# src/quivra/cli/commands.py

def cmd_validate(config_paths: list[Path]) -> int:
    """Validate configuration without executing metrics."""
    try:
        config = load_configs_from_paths(config_paths)
    except ConfigError as e:
        print_error(e)
        return 1
    
    errors: list[ValidationError] = []
    warnings: list[str] = []
    
    # Validate each data source
    for ds in config.data_sources:
        ds_errors, ds_warnings = validate_data_source(ds)
        errors.extend(ds_errors)
        warnings.extend(ds_warnings)
    
    # Validate each analysis task
    for task in config.analysis_tasks:
        task_errors, task_warnings = validate_analysis_task(task, config.data_sources)
        errors.extend(task_errors)
        warnings.extend(task_warnings)
    
    # Output results
    if warnings:
        for w in warnings:
            console.print(f"[yellow]⚠ {w}[/yellow]")
    
    if errors:
        console.print(f"\n[red]✗ Validation failed with {len(errors)} error(s)[/red]\n")
        for e in errors:
            print_validation_error(e)
        return 1
    
    console.print(f"[green]✓ Configuration is valid[/green]")
    console.print(f"  Data sources: {len(config.data_sources)}")
    console.print(f"  Analysis tasks: {len(config.analysis_tasks)}")
    return 0
```

**Output Example**:
```
$ quivra --validate -c config.yaml

⚠ Remote file 's3://bucket/data.parquet' cannot be verified without credentials
✗ Validation failed with 2 error(s)

┌─ Error 1 ───────────────────────────────────────────────────────────┐
│ File not found: data/missing.csv                                    │
│                                                                      │
│ Location: data_sources[0].files[1].path                             │
│ Check that the file exists and the path is correct.                 │
└──────────────────────────────────────────────────────────────────────┘

┌─ Error 2 ───────────────────────────────────────────────────────────┐
│ Unknown metric: 'column_nulll_percentage'                           │
│                                                                      │
│ Location: analysis_tasks[0].default_metrics[0]                      │
│ Did you mean: 'column_null_percentage'?                             │
│                                                                      │
│ Available metrics: column_null_percentage, column_mean, row_count   │
└──────────────────────────────────────────────────────────────────────┘
```

### 2.3 Rich Error Messages

**Dependency**: Add `rich>=13.0` to core dependencies (already lightweight).

**Error Display Architecture**:
```python
# src/quivra/cli/errors.py

from dataclasses import dataclass
from difflib import get_close_matches
from rich.console import Console
from rich.panel import Panel

console = Console()

@dataclass
class QuivraUserError:
    """User-facing error with context."""
    title: str
    message: str
    location: str | None = None
    suggestion: str | None = None
    available_options: list[str] | None = None

def print_error(error: QuivraUserError):
    """Print a formatted error panel."""
    lines = [error.message]
    
    if error.location:
        lines.append(f"\n[dim]Location: {error.location}[/dim]")
    
    if error.suggestion:
        lines.append(f"\n[cyan]Did you mean: {error.suggestion}?[/cyan]")
    
    if error.available_options and len(error.available_options) <= 10:
        lines.append(f"\n[dim]Available: {', '.join(error.available_options)}[/dim]")
    
    console.print(Panel(
        "\n".join(lines),
        title=f"[red]{error.title}[/red]",
        border_style="red",
    ))

def suggest_similar(typo: str, options: list[str], n: int = 3) -> str | None:
    """Find similar options for typo correction."""
    matches = get_close_matches(typo, options, n=n, cutoff=0.6)
    return matches[0] if matches else None
```

### 2.4 Multiple Output Formats

**CLI**:
```bash
quivra -c config.yaml                           # Default: markdown to stdout
quivra -c config.yaml --format json             # JSON to stdout
quivra -c config.yaml --format csv              # CSV to stdout
quivra -c config.yaml --format json -o out.json # JSON to file
quivra -c config.yaml --format parquet -o out.pq # Parquet requires -o
```

**Implementation**:
```python
# src/quivra/cli/output.py

from enum import Enum
import polars as pl
from tabulate import tabulate

class OutputFormat(str, Enum):
    MARKDOWN = "markdown"
    JSON = "json"
    CSV = "csv"
    PARQUET = "parquet"

def output_results(
    results: pl.DataFrame, 
    format: OutputFormat, 
    output_path: str | None = None
) -> None:
    """Write results in the specified format."""
    
    if format == OutputFormat.MARKDOWN:
        print(tabulate(
            results.to_pandas(), 
            headers="keys", 
            tablefmt="pipe",
            showindex=False
        ))
    
    elif format == OutputFormat.JSON:
        json_str = results.write_json(row_oriented=True)
        if output_path:
            Path(output_path).write_text(json_str)
        else:
            print(json_str)
    
    elif format == OutputFormat.CSV:
        csv_str = results.write_csv()
        if output_path:
            Path(output_path).write_text(csv_str)
        else:
            print(csv_str)
    
    elif format == OutputFormat.PARQUET:
        if not output_path:
            raise ConfigError(
                "Parquet output requires --output/-o path. "
                "Example: quivra -c config.yaml --format parquet -o results.parquet"
            )
        results.write_parquet(output_path)
        console.print(f"[green]Results written to {output_path}[/green]")
```

### 2.5 Semantic Exit Codes

**Exit Code Table**:
| Code | Constant | Meaning | Example |
|------|----------|---------|---------|
| 0 | `EXIT_SUCCESS` | All checks passed | Normal successful run |
| 1 | `EXIT_CONFIG_ERROR` | Configuration invalid | Missing file, bad YAML |
| 2 | `EXIT_DATA_ERROR` | Data loading failed | File not found, parse error |
| 3 | `EXIT_THRESHOLD_VIOLATION` | Quality thresholds exceeded | null% > 5 |
| 4 | `EXIT_METRIC_ERROR` | Metric execution failed | Metric raised exception |

**Implementation**:
```python
# src/quivra/errors.py

class ExitCode:
    SUCCESS = 0
    CONFIG_ERROR = 1
    DATA_ERROR = 2
    THRESHOLD_VIOLATION = 3
    METRIC_ERROR = 4
```

### 2.6 Quality Thresholds

**Rationale**: CI pipelines need pass/fail, not just reports.

**Config Syntax**:
```yaml
analysis_tasks:
  - name: data_quality_gate
    dataset: users
    view: column_global
    default_metrics: [column_null_percentage, column_uniqueness_percentage]
    
    # NEW: Thresholds for pass/fail
    thresholds:
      column_null_percentage:
        max: 5.0        # Fail if any column > 5% null
      column_uniqueness_percentage:
        min: 90.0       # Fail if any column < 90% unique
        
    # Alternative: column-specific thresholds
    column_thresholds:
      email:
        column_null_percentage: {max: 0}  # Email must never be null
        column_uniqueness_percentage: {min: 100}  # Email must be unique
```

**Implementation**:
```python
# In config.py
class ThresholdRule(BaseModel):
    min: float | None = None
    max: float | None = None

class AnalysisTask(BaseModel):
    # ... existing fields ...
    thresholds: dict[str, ThresholdRule] = Field(default_factory=dict)
    column_thresholds: dict[str, dict[str, ThresholdRule]] = Field(default_factory=dict)

# In evaluator.py
def check_thresholds(
    results: pl.DataFrame, 
    thresholds: dict[str, ThresholdRule],
    column_thresholds: dict[str, dict[str, ThresholdRule]]
) -> list[ThresholdViolation]:
    """Check results against thresholds, return violations."""
    violations = []
    
    for row in results.iter_rows(named=True):
        metric_name = row["metric"]
        value = row["value"]
        column = row.get("column")
        
        # Check global threshold
        if metric_name in thresholds:
            rule = thresholds[metric_name]
            if rule.max is not None and value > rule.max:
                violations.append(ThresholdViolation(
                    metric=metric_name, column=column, value=value,
                    threshold_type="max", threshold=rule.max
                ))
            if rule.min is not None and value < rule.min:
                violations.append(ThresholdViolation(
                    metric=metric_name, column=column, value=value,
                    threshold_type="min", threshold=rule.min
                ))
        
        # Check column-specific threshold
        if column and column in column_thresholds:
            # ... similar logic
    
    return violations
```

**CLI Output on Violation**:
```
$ quivra -c config.yaml
...results table...

✗ 2 threshold violation(s):
  • column_null_percentage on 'phone': 12.5 > max 5.0
  • column_uniqueness_percentage on 'email': 87.3 < min 90.0

Exit code: 3
```

---

## Phase 3: Metric System Improvements (Week 4-5)

**Goal**: Make the metric system more powerful, discoverable, and robust.

### Acceptance Criteria
- [ ] `quivra --list-metrics` shows all available metrics with descriptions
- [ ] Parameterized metrics work: `{name: column_regex_match, params: {pattern: "..."}}`
- [ ] At least 5 new built-in metrics added
- [ ] Metrics can be discovered from external packages via `metric_packages` config
- [ ] `MetricResult` wrapper standardizes returns (backward-compatible)

### 3.1 Metric Discovery Command

**CLI**:
```bash
$ quivra --list-metrics

🏹 Quivra Built-in Metrics
══════════════════════════════════════════════════════════════════════

COMPLETENESS
  column_null_percentage
    Percentage of null values in a column (0-100).
    Requires: ITERATES_OVER_COLUMNS
    Returns: float

  column_cardinality                                              [NEW]
    Count of distinct non-null values.
    Requires: ITERATES_OVER_COLUMNS
    Returns: int

VALIDITY
  column_regex_match                                              [NEW]
    Percentage of values matching a regex pattern.
    Requires: ITERATES_OVER_COLUMNS
    Parameters:
      pattern (str, required): Regex pattern to match
      ignore_nulls (bool, default=True): Exclude nulls from calculation
    Returns: float (0-100)

  column_range_check                                              [NEW]
    Percentage of values within specified min/max bounds.
    Requires: ITERATES_OVER_COLUMNS
    Parameters:
      min (float, optional): Minimum allowed value
      max (float, optional): Maximum allowed value
    Returns: float (0-100)

...

CUSTOM (from metric_packages)
  my_package.custom_metric
    [Loaded from 'my_custom_metrics' package]

══════════════════════════════════════════════════════════════════════
Total: 18 metrics (12 built-in, 6 custom)
```

### 3.2 Enhanced `@register` Decorator

**Current**:
```python
@register
class ColumnNullPercentage:
    name = "column_null_percentage"
    def __call__(self, df): ...
```

**Enhanced**:
```python
@register(
    name="column_null_percentage",  # Optional, falls back to class name
    category="completeness",
    description="Percentage of null values in a column (0-100).",
    returns="float",
    parameters=None,  # No parameters for this metric
)
class ColumnNullPercentage:
    def __call__(self, df: pl.LazyFrame) -> float:
        ...

@register(
    category="validity",
    description="Percentage of values matching a regex pattern.",
    returns="float",
    parameters={
        "pattern": {"type": "str", "required": True, "description": "Regex pattern"},
        "ignore_nulls": {"type": "bool", "default": True, "description": "Exclude nulls"},
    },
)
class ColumnRegexMatch:
    def __init__(self, pattern: str, ignore_nulls: bool = True):
        self.pattern = pattern
        self.ignore_nulls = ignore_nulls
    
    def __call__(self, df: pl.LazyFrame) -> float:
        ...
```

**Decorator Implementation**:
```python
# src/quivra/registry.py

from dataclasses import dataclass
from typing import Any

@dataclass
class MetricMetadata:
    """Metadata about a registered metric."""
    name: str
    category: str
    description: str
    returns: str
    parameters: dict[str, Any] | None
    requires_capabilities: set[ViewCapability]
    callable: Callable

_REGISTRY: dict[str, MetricMetadata] = {}

def register(
    cls_or_fn=None,
    *,
    name: str | None = None,
    category: str = "other",
    description: str = "",
    returns: str = "Any",
    parameters: dict[str, Any] | None = None,
):
    """
    Decorator to register a metric class or function.
    
    Can be used with or without arguments:
        @register
        class MyMetric: ...
        
        @register(category="validity", description="...")
        class MyMetric: ...
    """
    def decorator(cls_or_fn_inner):
        # Determine metric name
        metric_name = name or getattr(cls_or_fn_inner, "name", None) or cls_or_fn_inner.__name__
        
        # Get or infer capabilities
        caps = getattr(cls_or_fn_inner, "requires_capabilities", set())
        
        # Create metadata
        metadata = MetricMetadata(
            name=metric_name,
            category=category,
            description=description or cls_or_fn_inner.__doc__ or "",
            returns=returns,
            parameters=parameters,
            requires_capabilities=caps,
            callable=cls_or_fn_inner,
        )
        
        if metric_name in _REGISTRY:
            logger.warning(f"Re-registering metric '{metric_name}'")
        
        _REGISTRY[metric_name] = metadata
        
        # Return wrapped callable
        return _wrap_metric(cls_or_fn_inner, metric_name)
    
    # Handle @register vs @register(...)
    if cls_or_fn is not None:
        return decorator(cls_or_fn)
    return decorator
```

### 3.3 Parameterized Metrics in Config

**Config Syntax**:
```yaml
analysis_tasks:
  - name: email_validation
    dataset: users
    view: column_global
    column_metrics:
      - cols: [email]
        metrics:
          # Simple metric (no params)
          - column_null_percentage
          
          # Parameterized metric (dict form)
          - name: column_regex_match
            params:
              pattern: "^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\\.[a-zA-Z0-9-.]+$"
          
      - cols: [age]
        metrics:
          - name: column_range_check
            params:
              min: 0
              max: 150
```

**Config Model Update**:
```python
# src/quivra/config.py

class MetricSpec(BaseModel):
    """Specification for a parameterized metric."""
    name: str
    params: dict[str, Any] = Field(default_factory=dict)

class ColumnMetricRule(BaseModel):
    cols: list[str]
    metrics: list[str | MetricSpec]  # Allow both simple and parameterized

# Helper to normalize
def normalize_metric_spec(spec: str | MetricSpec | dict) -> MetricSpec:
    if isinstance(spec, str):
        return MetricSpec(name=spec)
    if isinstance(spec, dict):
        return MetricSpec(**spec)
    return spec
```

**Evaluator Update**:
```python
# src/quivra/evaluator.py

def get_metric_callable(spec: MetricSpec) -> Callable:
    """Get a callable metric, instantiated with params if needed."""
    metadata = registry.get_metadata(spec.name)
    
    if spec.params:
        # Metric needs instantiation with parameters
        metric_class = metadata.callable
        if not isinstance(metric_class, type):
            # It's a function, use partial
            return functools.partial(metric_class, **spec.params)
        # It's a class, instantiate
        return metric_class(**spec.params)
    else:
        # Simple metric, no params
        if isinstance(metadata.callable, type):
            return metadata.callable()
        return metadata.callable
```

### 3.4 New Built-in Metrics

**Priority Metrics for v1.0** (implement in order):

| Metric | Category | Params | Implementation Complexity |
|--------|----------|--------|---------------------------|
| `column_min` | basic_stats | none | Low |
| `column_max` | basic_stats | none | Low |
| `column_std` | basic_stats | none | Low |
| `column_median` | basic_stats | none | Low |
| `column_cardinality` | completeness | none | Low |
| `column_regex_match` | validity | `pattern`, `ignore_nulls` | Medium |
| `column_range_check` | validity | `min`, `max` | Medium |
| `column_enum_check` | validity | `allowed_values` | Medium |
| `row_duplicate_count` | consistency | `subset_cols` (optional) | Medium |
| `column_length_stats` | string | none | Medium |

**Example Implementation - `column_regex_match`**:
```python
# src/metrics/validity_checks.py

import re
import polars as pl
from quivra.registry import register
from quivra.capabilities import ViewCapability

@register(
    category="validity",
    description="Percentage of string values matching a regex pattern.",
    returns="float (0-100)",
    parameters={
        "pattern": {"type": "str", "required": True},
        "ignore_nulls": {"type": "bool", "default": True},
    },
)
class ColumnRegexMatch:
    requires_capabilities = {ViewCapability.ITERATES_OVER_COLUMNS}
    
    def __init__(self, pattern: str, ignore_nulls: bool = True):
        self.pattern = re.compile(pattern)
        self.ignore_nulls = ignore_nulls
    
    def __call__(self, df: pl.LazyFrame) -> float | None:
        schema = df.collect_schema()
        if not schema.names():
            return None
        
        col_name = schema.names()[0]
        
        # Collect the column
        series = df.select(pl.col(col_name)).collect().to_series()
        
        if self.ignore_nulls:
            series = series.drop_nulls()
        
        if len(series) == 0:
            return 100.0  # No values to check = 100% match
        
        # Check each value against pattern
        matches = series.map_elements(
            lambda x: bool(self.pattern.fullmatch(str(x))) if x is not None else False,
            return_dtype=pl.Boolean,
        )
        
        return (matches.sum() / len(series)) * 100.0
```

### 3.5 MetricResult Wrapper (Gradual Migration)

**Rationale**: Standardized returns fix Polars supertype errors and enable richer output.

**Design Decision**: Backward compatible. Old metrics returning raw values still work.

```python
# src/quivra/metric_result.py

from dataclasses import dataclass, field
from typing import Any
import json

@dataclass
class MetricResult:
    """Standardized container for metric output."""
    
    # Primary scalar value (for thresholds, comparisons)
    value: int | float | bool | None
    
    # Additional structured data (serialized to JSON in output)
    details: dict[str, Any] = field(default_factory=dict)
    
    # Error message if metric failed gracefully
    error: str | None = None
    
    # Metric execution metadata
    metadata: dict[str, Any] = field(default_factory=dict)
    
    def to_output_row(self) -> dict[str, Any]:
        """Convert to dict for DataFrame row."""
        row = {"value": self.value}
        
        if self.details:
            row["details"] = json.dumps(self.details)
        
        if self.error:
            row["error"] = self.error
        
        return row
    
    @classmethod
    def from_legacy(cls, raw_value: Any) -> "MetricResult":
        """Wrap a legacy metric return value."""
        if isinstance(raw_value, MetricResult):
            return raw_value
        if isinstance(raw_value, dict):
            # Dict output → use first numeric value as primary, rest as details
            primary = None
            for v in raw_value.values():
                if isinstance(v, (int, float)):
                    primary = v
                    break
            return cls(value=primary, details=raw_value)
        if isinstance(raw_value, (int, float, bool, type(None))):
            return cls(value=raw_value)
        # String or other → store as detail
        return cls(value=None, details={"raw": str(raw_value)})

# In evaluator.py, wrap all metric outputs:
def execute_metric(metric_fn, data) -> MetricResult:
    raw = metric_fn(data)
    return MetricResult.from_legacy(raw)
```

---

## Phase 4: View Strategy Simplification (Week 5-6)

**Goal**: Reduce cognitive overhead while maintaining flexibility.

### Acceptance Criteria
- [ ] `slice_column_iterative` merged into `column_global` with `columns` filter
- [ ] Strategy aliases work: `view: columns` (alias for `column_global`)
- [ ] Column filters support: explicit list, regex patterns, and ranges
- [ ] Deprecated strategies emit warnings, not errors

### 4.1 Simplify Strategy Set

**Current State**: 5 strategies with capability matching is overengineered for v1.

**Before** (v0.1):
```yaml
view: slice_column_iterative  # Why "slice"? Why "iterative"?
strategy_options:
  column_range: "score_a,score_z"
```

**After** (v1.0):
```yaml
view: column_global  # Or just: view: columns
strategy_options:
  columns: ["^score_.*$"]  # Cleaner column filter
```

**Strategy Consolidation**:

| Old Name | New Name | Alias | Status |
|----------|----------|-------|--------|
| `column_global` | `column_global` | `columns` | ✅ Primary |
| `grouped_column_iterative` | `grouped_column` | `grouped` | ✅ Simplified name |
| `slice_column_iterative` | — | — | ⚠️ Deprecated (use `column_global` + `columns` filter) |
| `slice_aggregate` | `aggregate` | `agg` | ✅ Simplified name |
| `predictor_target_correlation` | `correlation` | `corr` | ✅ Simplified name |

### 4.2 Unified Column Filtering

All column-iterating strategies gain a `columns` option:

```yaml
# Option 1: Explicit list
strategy_options:
  columns: ["name", "email", "phone"]

# Option 2: Regex pattern (detected by presence of regex chars)
strategy_options:
  columns: ["^score_.*$", "^metric_.*$"]

# Option 3: Range (for positional selection)
strategy_options:
  column_range: "score_a,score_z"  # Inclusive range

# Option 4: Exclude pattern
strategy_options:
  exclude_columns: ["^_.*$", "internal_id"]  # Exclude underscore-prefixed and internal_id
```

**Implementation**:
```python
# src/quivra/view_strategies.py

def resolve_columns(
    available: list[str],
    include: list[str] | None = None,
    exclude: list[str] | None = None,
    column_range: str | None = None,
) -> list[str]:
    """Resolve column filters to explicit column list."""
    result = available.copy()
    
    # Apply include filter
    if include:
        included = set()
        for pattern in include:
            if _is_regex(pattern):
                included.update(c for c in available if re.fullmatch(pattern, c))
            else:
                if pattern in available:
                    included.add(pattern)
        result = [c for c in available if c in included]
    
    # Apply range filter
    if column_range:
        start, end = column_range.split(",", 1)
        start_idx = available.index(start.strip())
        end_idx = available.index(end.strip())
        result = [c for c in result if start_idx <= available.index(c) <= end_idx]
    
    # Apply exclude filter
    if exclude:
        for pattern in exclude:
            if _is_regex(pattern):
                result = [c for c in result if not re.fullmatch(pattern, c)]
            else:
                result = [c for c in result if c != pattern]
    
    return result

def _is_regex(pattern: str) -> bool:
    """Heuristic: contains regex metacharacters."""
    return bool(re.search(r'[\^$*+?{}\[\]\\|()]', pattern))
```

### 4.3 Strategy Aliases

Make config more readable with aliases:

```yaml
# These are equivalent:
view: column_global
view: columns  # Alias

view: grouped_column_iterative  # Old verbose name
view: grouped_column            # New name
view: grouped                   # Alias

view: slice_aggregate  # Old name
view: aggregate        # New name
view: agg              # Alias

view: predictor_target_correlation  # Old verbose name
view: correlation                   # New name
view: corr                          # Alias
```

**Implementation**:
```python
# src/quivra/view_strategies.py

STRATEGY_ALIASES = {
    "columns": "column_global",
    "grouped": "grouped_column",
    "grouped_column": "grouped_column_iterative",  # Transition
    "agg": "aggregate",
    "aggregate": "slice_aggregate",
    "corr": "correlation",
    "correlation": "predictor_target_correlation",
}

def get_view_strategy_instance(name: str) -> ViewStrategy:
    """Get strategy instance, resolving aliases."""
    resolved = STRATEGY_ALIASES.get(name, name)
    
    # Emit deprecation warning for old names
    if name in ("slice_column_iterative", "grouped_column_iterative", "slice_aggregate"):
        logger.warning(
            f"View strategy '{name}' is deprecated. "
            f"Use '{resolved}' or an alias instead."
        )
    
    return _STRATEGIES[resolved]
```

### 4.4 Transforms Layer (Deferred to v1.1)

Per PLAN.md, this adds complexity. Document as future enhancement:

```yaml
# v1.1 planned syntax
data_sources:
  - name: metrics
    files: [...]
    transforms:
      - derive: "log_score = col('score').log()"
      - filter: "col('status') == 'complete'"
      - cast: {score: "Float64", id: "Int64"}
```

---

## Phase 5: Documentation & Developer Experience (Week 6-7)

**Goal**: Make Quivra self-explanatory and welcoming to new users.

### Acceptance Criteria
- [ ] README has quick-start that works in <5 minutes
- [ ] `quivra --help` is comprehensive and clear
- [ ] At least 6 example configs covering common use cases
- [ ] Interactive builder creates valid configs
- [ ] Contributing guide exists

### 5.1 README Structure

```markdown
# Quivra 🏹

*Aim fast. Measure true.*

Declarative data quality pipelines powered by Polars.

## Why Quivra?

- **Zero Python Required**: Define checks in YAML
- **Fast**: Polars lazy evaluation handles 100M+ rows
- **CI-Ready**: Semantic exit codes, JSON output, thresholds
- **Extensible**: Add custom metrics with `@register`

## Installation

pip install quivra                  # Core
pip install 'quivra[db]'            # + Database support
pip install 'quivra[all]'           # Everything

## Quick Start (2 minutes)

# 1. Create sample data
echo 'id,email,score
1,alice@example.com,95
2,,87
3,bob@test.com,92' > data.csv

# 2. Create config
cat > config.yaml << 'EOF'
data_sources:
  - name: users
    files:
      - alias: data
        path: data.csv

analysis_tasks:
  - name: quality_check
    dataset: users
    view: columns
    default_metrics: [column_null_percentage, column_mean]
    thresholds:
      column_null_percentage: {max: 10}
EOF

# 3. Run
quivra -c config.yaml

## Core Concepts
## Configuration Reference
## CLI Reference
## Custom Metrics
## FAQ
## Contributing
```

### 5.2 CLI Help Improvements

```bash
$ quivra --help

🏹 Quivra - Declarative Data Quality Pipelines

Usage: quivra [OPTIONS]

Options:
  -c, --config PATH      Config file(s) [required, repeatable]
  -o, --output PATH      Output file path (for parquet/csv)
  --format FORMAT        Output format: markdown|json|csv|parquet [default: markdown]
  --validate             Validate config without running
  --list-metrics         List all available metrics
  --build-config         Interactive config builder
  -v, --verbose          Increase verbosity (-v, -vv, -vvv)
  -q, --quiet            Suppress non-error output
  --version              Show version
  --help                 Show this message

Examples:
  quivra -c config.yaml                    Run with default markdown output
  quivra -c config.yaml --format json      Output as JSON
  quivra --validate -c config.yaml         Validate without running
  quivra --list-metrics                    Show available metrics
  quivra --build-config                    Create config interactively

Exit Codes:
  0  Success
  1  Configuration error
  2  Data loading error
  3  Threshold violation
  4  Metric execution error

Documentation: https://yzm1.github.io/quivra/
```

### 5.3 Example Configs

```
examples/
├── 01_basic_csv/
│   ├── README.md           # "Your first Quivra pipeline"
│   ├── config.yaml
│   └── data/
│       └── users.csv
│
├── 02_multi_source_join/
│   ├── README.md           # "Joining data from multiple files"
│   ├── config.yaml
│   └── data/
│       ├── orders.csv
│       └── customers.json
│
├── 03_parquet_s3/
│   ├── README.md           # "Working with Parquet on S3"
│   ├── config.yaml         # Uses s3:// paths
│   └── setup_credentials.md
│
├── 04_quality_gates/
│   ├── README.md           # "CI/CD integration with thresholds"
│   ├── config.yaml         # Has thresholds
│   └── .github/
│       └── workflows/
│           └── data-quality.yml
│
├── 05_custom_metrics/
│   ├── README.md           # "Writing your own metrics"
│   ├── config.yaml
│   ├── my_metrics.py       # Custom @register metrics
│   └── data/
│       └── sample.csv
│
└── 06_parameterized_metrics/
    ├── README.md           # "Configuring metrics with parameters"
    ├── config.yaml         # Uses column_regex_match, column_range_check
    └── data/
        └── contacts.csv
```

### 5.4 Interactive Builder

```python
# src/quivra/builder/interactive.py

"""Interactive configuration builder using questionary."""

import questionary
from pathlib import Path
from typing import Optional
import yaml

from ..config import (
    RootConfig, DataSourceDefinition, FileSource, 
    AnalysisTask, ColumnMetricRule
)
from ..registry import list_metrics

def run_interactive_builder(output_path: Optional[str] = None) -> None:
    """Guide user through creating a Quivra config interactively."""
    
    console = Console()
    console.print("\n🏹 [bold]Quivra Config Builder[/bold]\n")
    
    # Step 1: Data Sources
    console.print("[bold cyan]Step 1: Data Sources[/bold cyan]")
    data_sources = []
    
    while True:
        ds_name = questionary.text(
            "Data source name:",
            instruction="(e.g., 'users', 'orders')"
        ).ask()
        
        if not ds_name:
            break
            
        files = []
        console.print(f"  Adding files to '{ds_name}':")
        
        while True:
            file_path = questionary.path(
                "  File path (Enter to finish):",
                only_directories=False,
            ).ask()
            
            if not file_path:
                break
            
            path = Path(file_path)
            default_alias = path.stem
            alias = questionary.text(
                f"    Alias for {path.name}:",
                default=default_alias
            ).ask()
            
            files.append(FileSource(alias=alias, path=str(path)))
        
        if files:
            data_sources.append(DataSourceDefinition(name=ds_name, files=files))
            console.print(f"  ✓ Added data source '{ds_name}' with {len(files)} file(s)")
        
        if not questionary.confirm("Add another data source?", default=False).ask():
            break
    
    if not data_sources:
        console.print("[red]No data sources added. Exiting.[/red]")
        return
    
    # Step 2: Analysis Tasks
    console.print("\n[bold cyan]Step 2: Analysis Tasks[/bold cyan]")
    analysis_tasks = []
    
    available_metrics = list_metrics()
    metric_names = [m.name for m in available_metrics]
    
    while True:
        task_name = questionary.text(
            "Analysis task name:",
            instruction="(e.g., 'null_check', 'completeness')"
        ).ask()
        
        if not task_name:
            break
        
        dataset = questionary.select(
            "  Which data source?",
            choices=[ds.name for ds in data_sources]
        ).ask()
        
        view = questionary.select(
            "  View strategy:",
            choices=[
                {"name": "columns - Per-column metrics", "value": "columns"},
                {"name": "grouped - Grouped by column", "value": "grouped"},
                {"name": "aggregate - Whole-slice metrics", "value": "aggregate"},
            ]
        ).ask()
        
        metrics = questionary.checkbox(
            "  Select metrics:",
            choices=metric_names[:15],  # Show first 15
        ).ask()
        
        analysis_tasks.append(AnalysisTask(
            name=task_name,
            data_source_name=dataset,
            data_view_strategy=view,
            default_metrics=metrics,
        ))
        
        console.print(f"  ✓ Added task '{task_name}'")
        
        if not questionary.confirm("Add another task?", default=False).ask():
            break
    
    # Step 3: Output
    config = RootConfig(data_sources=data_sources, analysis_tasks=analysis_tasks)
    
    if not output_path:
        output_path = questionary.text(
            "\nSave config to:",
            default="quivra_config.yaml"
        ).ask()
    
    config_dict = config.model_dump(by_alias=True, exclude_none=True, exclude_defaults=True)
    
    with open(output_path, "w") as f:
        yaml.dump(config_dict, f, default_flow_style=False, sort_keys=False)
    
    console.print(f"\n[green]✓ Config saved to {output_path}[/green]")
    console.print(f"\nRun with: [bold]quivra -c {output_path}[/bold]")
```

---

## Phase 6: Testing & Quality (Week 7-8)

**Goal**: Achieve production-grade reliability.

### Acceptance Criteria
- [ ] 80%+ overall test coverage
- [ ] All public APIs have unit tests
- [ ] E2E tests cover CLI workflows
- [ ] Property-based tests for edge cases
- [ ] CI blocks PRs with failing tests

### 6.1 Test Coverage Targets

| Module | Target | Priority |
|--------|--------|----------|
| `config/*.py` | 95% | High |
| `registry.py` | 95% | High |
| `ingest/*.py` | 90% | High |
| `cli/*.py` | 80% | Medium |
| `evaluator.py` | 85% | High |
| `view_strategies.py` | 85% | Medium |
| `metrics/*.py` | 90% | High |
| **Overall** | **85%** | — |

### 6.2 Test Organization

```
tests/
├── conftest.py              # Shared fixtures
├── fixtures/                # Test data files
│   ├── sample.csv
│   ├── sample.json
│   ├── sample.parquet
│   └── configs/
│       ├── valid_basic.yaml
│       ├── valid_complex.yaml
│       └── invalid_*.yaml
│
├── unit/                    # Fast, isolated tests
│   ├── test_config_models.py
│   ├── test_config_loader.py
│   ├── test_registry.py
│   ├── test_ingest_csv.py
│   ├── test_ingest_parquet.py
│   ├── test_ingest_remote.py
│   ├── test_evaluator.py
│   ├── test_view_strategies.py
│   └── test_metrics/
│       ├── test_basic_stats.py
│       ├── test_validity.py
│       └── test_completeness.py
│
├── integration/             # Multi-component tests
│   ├── test_pipeline_csv.py
│   ├── test_pipeline_joins.py
│   ├── test_thresholds.py
│   └── test_custom_metrics.py
│
└── e2e/                     # Full CLI tests
    ├── test_cli_run.py
    ├── test_cli_validate.py
    ├── test_cli_list_metrics.py
    └── test_cli_build_config.py
```

### 6.3 Key Test Patterns

**Unit Test Example**:
```python
# tests/unit/test_config_loader.py

import pytest
from quivra.config.loader import substitute_env_vars
from quivra.errors import ConfigError

class TestEnvVarSubstitution:
    def test_basic_substitution(self, monkeypatch):
        monkeypatch.setenv("MY_PATH", "/data")
        assert substitute_env_vars("${MY_PATH}/file.csv") == "/data/file.csv"
    
    def test_dollar_sign_syntax(self, monkeypatch):
        monkeypatch.setenv("BUCKET", "my-bucket")
        assert substitute_env_vars("s3://$BUCKET/data") == "s3://my-bucket/data"
    
    def test_missing_var_strict_raises(self):
        with pytest.raises(ConfigError, match="MISSING_VAR"):
            substitute_env_vars("${MISSING_VAR}/file", strict=True)
    
    def test_missing_var_non_strict_passthrough(self):
        result = substitute_env_vars("${MISSING_VAR}/file", strict=False)
        assert result == "${MISSING_VAR}/file"
    
    def test_multiple_vars(self, monkeypatch):
        monkeypatch.setenv("A", "first")
        monkeypatch.setenv("B", "second")
        assert substitute_env_vars("${A}/${B}") == "first/second"
```

**E2E Test Example**:
```python
# tests/e2e/test_cli_run.py

import subprocess
import json
from pathlib import Path

def test_basic_pipeline_json_output(tmp_path):
    """Full pipeline with JSON output."""
    # Create test data
    data_file = tmp_path / "data.csv"
    data_file.write_text("id,value\n1,10\n2,\n3,30")
    
    # Create config
    config_file = tmp_path / "config.yaml"
    config_file.write_text(f"""
data_sources:
  - name: test
    files:
      - alias: data
        path: {data_file}
analysis_tasks:
  - name: check
    dataset: test
    view: columns
    default_metrics: [column_null_percentage]
""")
    
    # Run quivra
    result = subprocess.run(
        ["quivra", "-c", str(config_file), "--format", "json"],
        capture_output=True, text=True
    )
    
    assert result.returncode == 0
    output = json.loads(result.stdout)
    assert len(output) == 2  # Two columns: id, value
    
    # Find the null percentage for 'value' column
    value_result = next(r for r in output if r["column"] == "value")
    assert value_result["metric"] == "column_null_percentage"
    assert abs(value_result["value"] - 33.33) < 0.1  # ~33% null


def test_threshold_violation_exit_code(tmp_path):
    """Threshold violation returns exit code 3."""
    data_file = tmp_path / "data.csv"
    data_file.write_text("id,value\n1,\n2,\n3,")  # All null
    
    config_file = tmp_path / "config.yaml"
    config_file.write_text(f"""
data_sources:
  - name: test
    files:
      - alias: data
        path: {data_file}
analysis_tasks:
  - name: check
    dataset: test
    view: columns
    default_metrics: [column_null_percentage]
    thresholds:
      column_null_percentage:
        max: 50
""")
    
    result = subprocess.run(
        ["quivra", "-c", str(config_file)],
        capture_output=True, text=True
    )
    
    assert result.returncode == 3  # Threshold violation
    assert "threshold" in result.stderr.lower() or "violation" in result.stderr.lower()
```

**Property-Based Test Example**:
```python
# tests/unit/test_metrics/test_basic_stats.py

from hypothesis import given, strategies as st, assume
import polars as pl
import math

from quivra.metrics.basic_stats import ColumnMean, ColumnNullPercentage

class TestColumnMeanProperties:
    @given(st.lists(st.floats(allow_nan=False, allow_infinity=False), min_size=1))
    def test_mean_matches_polars(self, values):
        """Our metric should match Polars' built-in mean."""
        df = pl.DataFrame({"col": values}).lazy()
        result = ColumnMean()(df)
        expected = pl.DataFrame({"col": values})["col"].mean()
        
        if expected is None:
            assert result is None
        else:
            assert abs(result - expected) < 1e-10
    
    @given(st.lists(st.none() | st.floats(allow_nan=False), min_size=1))
    def test_null_percentage_bounds(self, values):
        """Null percentage should always be between 0 and 100."""
        df = pl.DataFrame({"col": values}).lazy()
        result = ColumnNullPercentage()(df)
        
        assert result is not None
        assert 0.0 <= result <= 100.0
```

---

## Phase 7: Performance & Scalability (Week 8)

**Goal**: Ensure Quivra handles real-world data volumes efficiently.

### Acceptance Criteria
- [ ] 10M row CSV processes in <30s on standard hardware
- [ ] Memory usage stays under 2x data size for lazy operations
- [ ] Benchmark suite exists and runs in CI
- [ ] Cache eviction prevents memory leaks

### 7.1 Benchmark Suite

**Create `benchmarks/` directory**:

```
benchmarks/
├── README.md              # How to run benchmarks
├── bench_ingest.py        # File loading benchmarks
├── bench_metrics.py       # Per-metric timing
├── bench_e2e.py           # Full pipeline benchmarks
└── generate_test_data.py  # Create large test files
```

**Implementation**:
```python
# benchmarks/bench_ingest.py

import time
import tempfile
from pathlib import Path
import polars as pl
from quivra.ingest import load_file
from quivra.config import FileSource

def bench_csv_load(rows: int, cols: int = 10) -> dict:
    """Benchmark CSV loading at various sizes."""
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / f"bench_{rows}x{cols}.csv"
        
        # Generate test data
        data = {f"col_{i}": range(rows) for i in range(cols)}
        pl.DataFrame(data).write_csv(path)
        file_size_mb = path.stat().st_size / (1024 * 1024)
        
        # Time the load
        start = time.perf_counter()
        lf = load_file(FileSource(alias="bench", path=str(path)))
        schema = lf.collect_schema()  # Force schema inference
        schema_time = time.perf_counter() - start
        
        # Time full collection
        start = time.perf_counter()
        _ = lf.collect()
        collect_time = time.perf_counter() - start
        
        return {
            "rows": rows,
            "cols": cols,
            "file_size_mb": round(file_size_mb, 2),
            "schema_time_s": round(schema_time, 4),
            "collect_time_s": round(collect_time, 4),
            "rows_per_sec": int(rows / collect_time),
        }

if __name__ == "__main__":
    print("Quivra CSV Loading Benchmarks")
    print("=" * 60)
    
    for rows in [10_000, 100_000, 1_000_000, 10_000_000]:
        result = bench_csv_load(rows)
        print(
            f"Rows: {result['rows']:>12,} | "
            f"Size: {result['file_size_mb']:>6.1f} MB | "
            f"Schema: {result['schema_time_s']:.3f}s | "
            f"Collect: {result['collect_time_s']:.3f}s | "
            f"{result['rows_per_sec']:,} rows/s"
        )
```

**CI Integration** (optional slow job):
```yaml
# .github/workflows/ci.yml - add benchmark job
benchmark:
  runs-on: ubuntu-latest
  if: github.event_name == 'push' && github.ref == 'refs/heads/main'
  steps:
    - uses: actions/checkout@v4
    - uses: actions/setup-python@v5
      with:
        python-version: "3.12"
    - run: pip install -e ".[dev]"
    - run: python benchmarks/bench_ingest.py
```

### 7.2 Memory Optimization

**Problem**: `@functools.cache` (unbounded) can cause memory leaks.

**Solution 1**: Use `@lru_cache` with bounded size.

```python
# src/quivra/ingest/csv.py

import os
from functools import lru_cache

# Configurable cache size (default 32 files)
_CACHE_SIZE = int(os.environ.get("QUIVRA_FILE_CACHE_SIZE", "32"))

@lru_cache(maxsize=_CACHE_SIZE)
def _read_csv_cached(path_str: str) -> pl.LazyFrame:
    """Read CSV with bounded cache."""
    return pl.scan_csv(path_str, infer_schema_length=1000)
```

**Solution 2**: Optional cache clearing between runs.

```python
# src/quivra/ingest/__init__.py

def clear_file_cache():
    """Clear all cached file reads. Call between independent pipeline runs."""
    _read_csv_cached.cache_clear()
    _read_parquet_cached.cache_clear()
    _read_json_cached.cache_clear()
    logger.debug("File cache cleared")
```

**CLI Flag** (for long-running processes):
```bash
quivra -c config.yaml --no-cache  # Disable file caching
```

### 7.3 Lazy Evaluation Best Practices

Document and enforce lazy-first patterns:

```python
# ❌ BAD: Eager collection in metric
def bad_metric(df: pl.LazyFrame) -> float:
    collected = df.collect()  # Materializes entire dataset
    return collected["col"].mean()

# ✅ GOOD: Stay lazy as long as possible
def good_metric(df: pl.LazyFrame) -> float:
    result = df.select(pl.col("col").mean()).collect()
    return result.item()
```

### 7.4 Streaming Large Results

For pipelines with millions of result rows (rare but possible):

```python
# src/quivra/cli/output.py

def stream_results_to_parquet(
    results_generator: Iterator[dict], 
    output_path: str,
    batch_size: int = 10_000
):
    """Stream results to Parquet without loading all into memory."""
    batch = []
    writer = None
    
    for result in results_generator:
        batch.append(result)
        
        if len(batch) >= batch_size:
            df = pl.DataFrame(batch)
            if writer is None:
                writer = pl.ParquetWriter(output_path, df.schema)
            writer.write(df)
            batch = []
    
    # Write remaining
    if batch:
        df = pl.DataFrame(batch)
        if writer is None:
            writer = pl.ParquetWriter(output_path, df.schema)
        writer.write(df)
    
    if writer:
        writer.close()
```

---

## Phase 8: Release & Launch (Week 9)

**Goal**: Ship v0.2.0 to TestPyPI for validation, then v1.0.0 to production PyPI after testing.

### Acceptance Criteria
- [ ] `pip install quivra` works globally
- [ ] GitHub Release with changelog
- [ ] Documentation site live
- [ ] At least one external user has tried it

### 8.1 Versioning Strategy

**SemVer Milestones**:

| Version | Phase | Key Features |
|---------|-------|--------------|
| 0.2.0 | Phase 0 | Foundation fixes, CI/CD |
| 0.3.0 | Phase 1 | Parquet, URL support |
| 0.4.0 | Phase 2 | Validation, exit codes, thresholds |
| 0.5.0 | Phase 3 | New metrics, parameterization |
| 0.6.0 | Phase 4 | Strategy simplification |
| 0.8.0 | Phase 5-6 | Docs, testing complete |
| 0.9.0 | Phase 7 | Performance, beta release |
| **0.2.0** | Phase 8 | **Testing release (TestPyPI)** |
| **1.0.0** | Post-testing | **Stable production release** |

### 8.2 Pre-Release Checklist

**Code Quality**:
- [ ] All tests pass on Python 3.10, 3.11, 3.12, 3.13
- [ ] Ruff lint passes with zero warnings
- [ ] Mypy type check passes
- [ ] Coverage ≥ 80%
- [ ] No `# TODO` or `FIXME` in shipped code (or tracked in issues)

**Documentation**:
- [ ] README has working quick-start
- [ ] CHANGELOG.md is up to date
- [ ] All CLI commands have `--help`
- [ ] Example configs work out of the box
- [ ] Contributing guide exists

**Packaging**:
- [ ] `pyproject.toml` metadata complete
- [ ] LICENSE file present (Apache 2.0)
- [ ] NOTICE file updated if needed
- [ ] `python -m build` produces valid wheel
- [ ] Install from wheel works: `pip install dist/quivra-*.whl`

### 8.3 PyPI Publishing

**Test PyPI First**:
```bash
# Build
python -m build

# Upload to Test PyPI
python -m twine upload --repository testpypi dist/*

# Test install
pip install --index-url https://test.pypi.org/simple/ quivra

# Verify
quivra --version
quivra --list-metrics
```

**Production PyPI**:
```bash
# Tag release
git tag -a v0.2.0 -m "Release v0.2.0 - Testing Release"
git push origin v0.2.0

# Upload to PyPI
python -m twine upload dist/*

# Verify
pip install quivra
quivra --version
```

**GitHub Actions Automation** (optional):
```yaml
# .github/workflows/publish.yml
name: Publish to PyPI

on:
  release:
    types: [published]

jobs:
  publish:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install build twine
      - run: python -m build
      - run: twine upload dist/*
        env:
          TWINE_USERNAME: __token__
          TWINE_PASSWORD: ${{ secrets.PYPI_API_TOKEN }}
```

### 8.4 Announcement Strategy

**Day 0 (Release)**:
1. Create GitHub Release with detailed changelog
2. Tweet/post on X with demo GIF
3. Post on LinkedIn

**Week 1**:
1. Submit to Python Weekly newsletter
2. Post on r/Python and r/dataengineering
3. Submit PR to Awesome Polars list

**Ongoing**:
1. Monitor GitHub Issues for early adopter feedback
2. Respond to first issues within 24 hours
3. Consider writing a blog post with real-world use case

---

## Success Criteria for 9-9.5 Rating

| Criterion | Requirement | Validation |
|-----------|-------------|------------|
| **Complete** | All advertised features work | Manual QA of README examples |
| **Reliable** | 80%+ test coverage, CI green | `pytest --cov` report |
| **Documented** | User can start in <5 min | Time a new user following README |
| **Usable** | Clear errors, helpful `--help` | No stack traces for config errors |
| **Performant** | 10M rows in <30s | Benchmark suite |
| **Extensible** | Custom metric in <20 lines | Example in docs |
| **Published** | `pip install quivra` works | Test in fresh virtualenv |
| **Polished** | No typos, consistent style | `ruff check` and manual review |
| **Validated** | At least 1 external user | GitHub star or issue from non-maintainer |

---

## Timeline Summary

```
Week 1    ████████████████████ Phase 0: Foundation
Week 2-3  ████████████████████████████████████████ Phase 1: Data Sources
Week 3-4  ████████████████████████████████████████ Phase 2: Robustness
Week 4-5  ████████████████████████████████████████ Phase 3: Metrics
Week 5-6  ████████████████████████████████████████ Phase 4: Views
Week 6-7  ████████████████████████████████████████ Phase 5: Docs
Week 7-8  ████████████████████████████████████████ Phase 6: Testing
Week 8    ████████████████████ Phase 7: Performance
Week 9    ████████████████████ Phase 8: Release
          ────────────────────────────────────────────────────
          Estimated: 8-10 weeks solo, 4-5 weeks with two developers
```

---

## Appendix A: Dependency Changes

**Core Dependencies (required)**:
```toml
dependencies = [
    "polars[pyarrow]>=1.29",
    "pydantic>=2.11",
    "pyyaml>=6.0",
    "tabulate>=0.9",
    "rich>=13.0",           # NEW: Better CLI output
    "questionary>=2.1.0",   # For interactive builder
]
```

**Optional Dependencies**:
```toml
[project.optional-dependencies]
db = ["connectorx>=0.3"]    # Database connector (v1.1)
ml = ["scikit-learn"]       # ML metrics
llm = ["openai>=1.0"]       # LLM metrics
dev = [
    "pytest>=8.0",
    "pytest-cov>=4.0",
    "hypothesis>=6.100",    # NEW: Property-based testing
    "ruff>=0.4",
    "mypy>=1.10",
]
```

---

## Appendix B: Non-Goals (Explicit Scope Boundaries)

These features are **intentionally excluded** from v1.0:

| Feature | Reason | Alternative |
|---------|--------|-------------|
| GUI/Web Interface | Scope creep, CLI-first | Use JSON output with external dashboards |
| Scheduling | Not core competency | Use cron, Airflow, Prefect, etc. |
| Alerting | Thin abstraction over exit codes | Use CI/CD notifications |
| ETL/Transforms | Different problem space | Use Polars directly, dbt, etc. |
| Multi-language SDKs | Maintenance burden | Python-only for now |
| Streaming/Real-time | Batch-first design | Polars streaming is experimental |
| Metric History | Storage complexity | Output to files, use external store |
| Authentication | Cloud-specific complexity | Rely on Polars/fsspec defaults |

---

## Appendix C: Migration Notes

### Config Changes from v0.1 to v1.0

**Deprecated Fields** (still work with warning):
```yaml
# v0.1 (deprecated)
view: slice_column_iterative
view: grouped_column_iterative
view: slice_aggregate

# v1.0 (preferred)
view: columns
view: grouped
view: aggregate
```

**New Fields**:
```yaml
# v1.0 additions
analysis_tasks:
  - name: check
    thresholds:              # NEW
      column_null_percentage:
        max: 5.0
    strategy_options:
      columns: ["^score_.*$"]  # NEW: column filtering
      exclude_columns: [...]   # NEW: exclusion
```

**Migration Command** (planned):
```bash
quivra migrate-config old_config.yaml new_config.yaml
```
