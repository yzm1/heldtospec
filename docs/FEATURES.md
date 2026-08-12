# Quivra Feature List

A comprehensive overview of all features available in Quivra v0.3.0.

---

## Table of Contents

- [Core Features](#core-features)
- [Data Source Support](#data-source-support)
- [Analysis Scopes](#analysis-scopes)
- [Built-in Metrics](#built-in-metrics)
- [Configuration System](#configuration-system)
- [CLI Interface](#cli-interface)
- [Output Formats](#output-formats)
- [Extensibility](#extensibility)
- [Performance Features](#performance-features)
- [Developer Experience](#developer-experience)

---

## Core Features

| Feature | Description | Status |
|---------|-------------|--------|
| **Declarative YAML Config** | Define all quality checks in plain YAML—no Python required | ✅ Stable |
| **Polars-Powered Engine** | Uses Polars LazyFrames for memory-efficient, columnar processing | ✅ Stable |
| **Lazy Evaluation** | Data is loaded and processed lazily for optimal performance | ✅ Stable |
| **Threshold Validation** | Set min/max thresholds with automatic exit codes for CI/CD | ✅ Stable |
| **Multi-Source Joins** | Join multiple files/tables within a single data source | ✅ Stable |
| **Cross-Table References** | Reference other data sources in metrics (e.g., referential integrity) | ✅ Stable |
| **Plugin Architecture** | Extend with custom metrics, data loaders, and output formats | ✅ Stable |

---

## Data Source Support

### Local Files

| Format | Extension | Status | Notes |
|--------|-----------|--------|-------|
| CSV | `.csv`, `.tsv` | ✅ Stable | Auto-detect delimiter |
| JSON | `.json` | ✅ Stable | Supports nested JSON |
| JSONL/NDJSON | `.jsonl`, `.ndjson` | ✅ Stable | Line-delimited JSON |
| Parquet | `.parquet` | ✅ Stable | Recommended for large datasets |
| Arrow/Feather | `.arrow`, `.feather` | ✅ Stable | Apache Arrow format |
| Excel | `.xlsx`, `.xls` | ✅ Stable | Requires `quivra[excel]` |
| XML | `.xml` | ✅ Stable | Requires `quivra[xml]` |
| YAML | `.yaml`, `.yml` | ✅ Stable | Config-like data files |
| TOML | `.toml` | ✅ Stable | Config-like data files |
| SQLite | `.sqlite`, `.db` | ✅ Stable | Requires `quivra[db]` |

### Remote Sources

| Source | Status | Notes |
|--------|--------|-------|
| S3 | ✅ Stable | Uses AWS credentials from environment |
| HTTP/HTTPS | ✅ Stable | Direct URL loading |
| GCS | ⏳ Planned | Google Cloud Storage |

### Database Connections

| Database | Status | Notes |
|----------|--------|-------|
| PostgreSQL | ✅ Stable | Via connectorx, requires `quivra[db]` |
| MySQL | ✅ Stable | Via connectorx, requires `quivra[db]` |
| SQLite | ✅ Stable | Via connectorx, requires `quivra[db]` |

---

## Analysis Scopes

| Scope | Key | Description | Use Case |
|-------|-----|-------------|----------|
| **Each Column** | `each_column` | Run metrics on each column independently | Per-column null checks, statistics |
| **Per Group** | `per_group` | Group by column(s), run metrics per group | Time-series stability, entity-level checks |
| **Table-Wide** | `table` | Run metrics on the entire table | Row count, duplicate detection |
| **Column Range** | `column_range` | Run metrics on a subset of columns | Targeted analysis |
| **Correlation** | `correlation` | Analyze relationships between column pairs | Pearson correlation, co-occurrence |
| **Row-Level** | `row` | Evaluate conditions per row | Row-level validation rules |

---

## Built-in Metrics

Quivra includes **68+ built-in metrics** across these categories:

### Basic Statistics
- `row_count` – Total row count
- `column_count` – Total column count
- `column_mean`, `column_median`, `column_min`, `column_max`
- `column_stddev`, `column_variance`
- `column_sum`, `column_percentile`
- `column_length_stats`, `column_min_length`, `column_max_length`

### Completeness
- `column_null_percentage` – Percentage of null values
- `column_null_count` – Count of null values
- `column_cardinality` – Count of unique values
- `column_uniqueness_percentage` – Percentage of unique values
- `column_existence` – Check if column exists
- `column_type_check` – Validate column data types

### Validity
- `allowed_values` – Check values against whitelist
- `date_format_check` – Validate date formats
- `email_format_validity` – Check email format
- `pattern_match` – Regex pattern validation
- `range_check` – Check numeric ranges
- `json_validity` – Validate JSON column content

### Consistency
- `duplicate_row_count` – Count duplicate rows
- `cross_column_consistency` – Check column relationships
- `schema_match` – Validate against expected schema
- `column_order_check` – Verify column ordering

### Referential Integrity
- `referential_integrity` – Foreign key validation
- `orphan_record_count` – Count orphan records

### Stability (Time-Series)
- `cross_run_output_stability` – Compare across runs
- `drift_detection` – Detect data drift
- `temporal_consistency` – Time-based consistency

### ML Metrics (requires `quivra[ml]`)
- `pearson_r` – Pearson correlation coefficient
- `linreg_r2` – Linear regression R²

### LLM Metrics (requires `quivra[llm]`)
- `reasoning_coherence` – LLM-based coherence check
- `reasoning_factuality` – LLM-based factuality check

---

## Configuration System

### Config Format
| Feature | Description |
|---------|-------------|
| **YAML v0.2** | Current config schema version |
| **Version Migration** | Automatic migration from v0.1 → v0.2 |
| **Config Inheritance** | Merge multiple config files |
| **Aliasing** | Legacy keys supported via aliases |
| **Validation** | Schema validation with helpful error messages |

### Config Sections
| Section | Purpose |
|---------|---------|
| `sources` | Define data sources (files, databases, joins) |
| `validate` | Define validation tasks with metrics and thresholds |
| `global_options` | Set defaults for all tasks |
| `metric_packages` | Import custom metric modules |

---

## CLI Interface

```bash
quivra [OPTIONS] -c CONFIG_FILE [CONFIG_FILE ...]
```

### Main Commands

| Flag | Description |
|------|-------------|
| `-c`, `--config` | Config file(s) to load |
| `--validate` | Validate config without running |
| `--dry-run` | Show what would run without executing |
| `--list-metrics` | List all available metrics |
| `--format` | Output format (table, json, csv, parquet, etc.) |
| `--out` | Output file path |
| `-v`, `--verbose` | Increase verbosity |
| `-q`, `--quiet` | Suppress non-error output |

### Builder Command

```bash
quivra --build-config
```

Interactive config builder with:
- Data source wizard
- Metric selection
- Threshold configuration
- YAML generation

### Watch Mode

```bash
quivra watch -c config.yaml
```

Continuous monitoring with:
- File system watching
- Scheduled re-runs
- Delta reporting

---

## Output Formats

| Format | Flag | Description |
|--------|------|-------------|
| **Table** | `--format table` | Pretty-printed Markdown table (default) |
| **JSON** | `--format json` | Machine-readable JSON |
| **JSONL** | `--format jsonl` | Line-delimited JSON |
| **CSV** | `--format csv` | Comma-separated values |
| **Parquet** | `--format parquet` | Apache Parquet (efficient for large results) |
| **Markdown** | `--format markdown` | GitHub-flavored Markdown |

### Output Plugins

Custom output targets are supported:
- File output (`--out path/to/file`)
- Stdout (default)
- Custom plugins via extension API

---

## Extensibility

### Custom Metrics

```python
from quivra.registry import register

@register
def my_metric(lf: pl.LazyFrame) -> float:
    """My custom quality metric."""
    return lf.collect().height / 1000
```

### Custom Data Loaders

```python
from quivra.ingest import register_loader

@register_loader(".custom")
def load_custom(path: str) -> pl.LazyFrame:
    # Custom loading logic
    return pl.scan_csv(path)
```

### Custom Output Plugins

```python
from quivra.output import OutputTarget

class MyOutput(OutputTarget):
    def write(self, results, config):
        # Custom output logic
        pass
```

---

## Performance Features

| Feature | Description |
|---------|-------------|
| **Lazy Evaluation** | Data loaded only when needed |
| **Streaming** | Process larger-than-memory datasets |
| **Parallel Execution** | Multi-threaded metric execution |
| **Column Pruning** | Only load required columns |
| **Predicate Pushdown** | Filter early in the pipeline |
| **Schema Caching** | Cache file schemas for repeated access |

### Memory Optimization

- Prefer Parquet format for large files
- Use `scope: each_column` for column-independent metrics
- Enable streaming mode for very large datasets

---

## Developer Experience

### Testing Support

| Feature | Description |
|---------|-------------|
| `--validate` | Config validation before execution |
| `--dry-run` | Preview execution plan |
| Fixtures | Test fixtures in `tests/conftest.py` |
| Property Tests | Hypothesis-based property testing |

### Debugging

| Feature | Description |
|---------|-------------|
| `-v` / `-vv` / `-vvv` | Verbose logging levels |
| `QUIVRA_LOG_LEVEL` | Environment-based log level |
| Error Suggestions | "Did you mean?" for typos |
| Stack Traces | Full traces with `--verbose` |

### CI/CD Integration

| Exit Code | Meaning |
|-----------|---------|
| 0 | Success, all checks passed |
| 1 | Configuration error |
| 2 | Execution error |
| 3 | Threshold violation |

---

## Installation Options

```bash
# Core only
pip install quivra

# With ML metrics
pip install "quivra[ml]"

# With LLM metrics
pip install "quivra[llm]"

# With database support
pip install "quivra[db]"

# With Excel support
pip install "quivra[excel]"

# All optional features
pip install "quivra[all]"
```

---

## Version History

| Version | Status | Notes |
|---------|--------|-------|
| v0.3.0 | Current | Scope refactor, documentation updates |
| v0.2.0 | Stable | Config v0.2, cross-table references |
| v0.1.0 | Legacy | Initial release |

---

## See Also

- [Getting Started](GETTING_STARTED.md) – Quick start guide
- [Configuration Reference](CONFIG_REFERENCE.md) – Full YAML schema
- [Metrics Reference](METRICS.md) – All built-in metrics
- [Custom Metrics](CUSTOM_METRICS.md) – Writing custom metrics
- [Performance Guide](PERFORMANCE.md) – Optimization tips
