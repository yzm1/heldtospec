# HeldToSpec feature list

A comprehensive overview of the features available in HeldToSpec 0.4.0. These
capabilities support one operating model: define a reviewable validation spec,
enforce it from any batch pipeline that can launch a process—or through the
Python API—and emit an automation-ready decision.

---

## Table of contents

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

## Core features

| Feature | Description | Status |
|---------|-------------|--------|
| **Declarative YAML Config** | Define all quality checks in plain YAML—no Python required | ✅ Current |
| **Polars-Powered Engine** | Uses Polars LazyFrames for columnar processing | ✅ Current |
| **Lazy Evaluation** | File scans and metric plans use Polars LazyFrames where supported | ✅ Current |
| **Threshold Validation** | Set min/max thresholds with automatic exit codes for CI/CD | ✅ Current |
| **Multi-Source Joins** | Join multiple files/tables within a single data source | ✅ Current |
| **Cross-Table References** | Reference other data sources in metrics (e.g., referential integrity) | ✅ Current |
| **Plugin Architecture** | Extend with custom metrics, data loaders, and output formats | ✅ Current |

---

## Data source support

### Local files

| Format | Extension | Status | Notes |
|--------|-----------|--------|-------|
| CSV | `.csv`, `.tsv` | ✅ Current | Delimited text |
| JSON | `.json` | ✅ Current | Supports nested JSON |
| JSONL/NDJSON | `.jsonl`, `.ndjson` | ✅ Current | Line-delimited JSON |
| Parquet | `.parquet` | ✅ Current | Lazy Polars scan |
| Arrow/Feather | `.arrow`, `.feather` | ✅ Current | Apache Arrow format |
| Avro | `.avro` | ✅ Current | Eager Polars/PyArrow read |
| Excel | `.xlsx`, `.xls` | ✅ Current | Requires `heldtospec[excel]` |
| XML | `.xml` | ✅ Current | Requires `heldtospec[xml]` |
| YAML | `.yaml`, `.yml` | ✅ Current | Structured data files |
| TOML | `.toml` | ✅ Current | Structured data files |
| SQLite | `.sqlite`, `.db`, `.sqlite3` | ✅ Current | Standard-library fallback; `heldtospec[db]` enables ConnectorX |
| DuckDB | `.duckdb`, `.db` | ✅ Current | Requires `heldtospec[duckdb]`; `.db` is auto-detected |
| Delta Lake | `.delta` table directory | ✅ Current | Requires `heldtospec[delta]` |
| Apache Iceberg | `.iceberg` metadata/table | ✅ Current | Requires `heldtospec[iceberg]` |

### Remote sources

| Source | Status | Notes |
|--------|--------|-------|
| S3 | ✅ Current | `s3://`; requires `heldtospec[s3]` |
| HTTP/HTTPS | ✅ Current | `http://` or `https://` |
| GCS | ✅ Current | `gs://`; requires `heldtospec[gcs]` |
| Azure Blob/Data Lake | ✅ Current | `abfs://`; requires `heldtospec[azure]` |

### Database connections

| Database | Status | Notes |
|----------|--------|-------|
| PostgreSQL | ✅ Current | Via ConnectorX; requires `heldtospec[db]` |
| MySQL | ✅ Current | Via ConnectorX; requires `heldtospec[db]` |
| SQLite | ✅ Current | Via ConnectorX; requires `heldtospec[db]` |

---

## Analysis scopes

| Scope | Key | Description | Use Case |
|-------|-----|-------------|----------|
| **Each Column** | `each_column` | Run metrics on each column independently | Per-column null checks, statistics |
| **Per Group** | `per_group` | Group by one column, order rows, and run metrics per group | Time-series stability, entity-level checks |
| **Table-Wide** | `table` | Run metrics on the entire table | Row count, duplicate detection |
| **Column Range** | `column_range` | Run metrics on a subset of columns | Targeted analysis |
| **Correlation** | `correlation` | Analyze predictor relationships with a target | Pearson correlation |
| **Row-Level** | `each_row` | Evaluate a compatible row expression across the selected table | Row-level validation rules |
| **Sampled** | `sampled` | Evaluate a configured sample | Large-dataset spot checks |
| **Partitioned** | `partitioned` | Evaluate partitions independently | Partition health checks |
| **Windowed** | `windowed` | Evaluate ordered rolling windows | Time-window monitoring |

---

## Built-in metrics

HeldToSpec includes **83 registered core metric names**. The complete, registry-
checked list is in the [metrics reference](METRICS.md); representative metrics
include:

### Basic statistics
- `row_count` – Total row count
- `column_mean`, `column_median`, `column_min`, `column_max`
- `column_stddev`, `column_skewness`, `column_kurtosis`
- `column_sum`, `column_percentile`
- `column_length_stats`, `column_min_length`, `column_max_length`

### Completeness
- `column_null_percentage` – Percentage of null values
- `column_cardinality` – Count of unique values
- `column_uniqueness_percentage` – Percentage of unique values
- `column_existence` – Check if column exists
- `data_exists_in_slice` – Check whether a slice contains rows

### Validity
- `allowed_values` – Check values against whitelist
- `date_format_consistency` – Validate date formats
- `email_format` – Check email format
- `regex_match` – Regex pattern validation
- `range_check` – Check numeric ranges
- `json_parseable` – Validate JSON column content

### Consistency
- `duplicate_row_count` – Count duplicate rows
- `schema_match` – Validate against expected schema
- `schema_drift` – Compare current and reference schemas
- `column_order_check` – Verify column ordering

### Referential integrity
- `referential_integrity` – Foreign key validation
- `orphan_count`, `orphan_rows` – Count or sample orphan records
- `join_cardinality`, `cardinality_match` – Inspect relationship cardinality

### Stability (time-series)
- `cross_run_output_stability` – Compare across runs
- `population_stability_index`, `ks_test` – Detect distribution drift
- `volume_anomaly`, `value_anomaly_zscore` – Detect anomalous volume or values

### Correlation
- `pearson_r` – Pearson correlation coefficient

### Metrics from the extension packages

These are not built in. They come from the `heldtospec-ml` and
`heldtospec-llm` packages under `packages/`. Those packages are not published
to PyPI and install only from a clone of the repository.

- `linreg_r2` – Linear regression R² (`heldtospec-ml`)
- `reasoning_quality_assessment_llm` – Length-based reasoning-quality heuristic (`heldtospec-llm`)
- `reasoning_consistency_heuristic` – Flags uncertainty language paired with high scores (`heldtospec-llm`)

---

## Configuration system

### Config format
| Feature | Description |
|---------|-------------|
| **YAML v0.2** | Current config schema version (independent of package 0.4.0) |
| **Version Migration** | Automatic migration from v0.1 → v0.2 |
| **Config Inheritance** | Merge multiple config files |
| **Aliasing** | Legacy keys supported via aliases |
| **Validation** | Schema validation with helpful error messages |

### Config sections
| Section | Purpose |
|---------|---------|
| `sources` | Define data sources (files, databases, joins) |
| `validate` | Define validation tasks with metrics and thresholds |
| `metric_packages` | Import custom metric modules |
| `outputs` | Configure result destinations |
| `runtime` | Configure health and logging behavior |
| `degradation` | Configure partial-failure handling |

---

## CLI interface

```bash
heldtospec [OPTIONS] -c CONFIG_FILE [-c OVERRIDE_FILE ...]
```

### Main commands

| Flag | Description |
|------|-------------|
| `-c`, `--config` | Config file(s) to load |
| `--validate`, `--dry-run` | Validate config and data references without running metrics |
| `--validate-config` | Validate syntax/schema without loading data |
| `--plan` | Show what would run without executing |
| `--list-metrics` | List all available metrics |
| `--format` | Output format (table, json, csv, parquet, etc.) |
| `--out` | Output file path |
| `-v`, `--verbose` | Increase verbosity |
| `-q`, `--quiet` | Suppress non-error output |

### Builder command

```bash
heldtospec --build-config
```

Interactive config builder with:
- Data source wizard
- Metric selection
- Threshold configuration
- YAML generation

### Watch mode

```bash
heldtospec watch run -c config.yaml
```

Anomaly detection with:

- baseline learning from prior JSON result files;
- z-score, IQR, and MAD detectors;
- per-task sensitivity and minimum-sample configuration; and
- nonzero exit status when an anomaly is found.

See [Anomaly Detection](ANOMALY_DETECTION.md).

---

## Output formats

| Format | Flag | Description |
|--------|------|-------------|
| **Table** | `--format table` | Rich terminal table (default) |
| **JSON** | `--format json` | Machine-readable JSON |
| **CSV** | `--format csv` | Comma-separated values |
| **Parquet** | `--format parquet` | Apache Parquet (efficient for large results) |
| **Markdown** | `--format markdown` | GitHub-flavored Markdown |
| **YAML** | `--format yaml` | Structured validation report |
| **JUnit** | `--format junit` | CI-compatible XML report |

### Output plugins

Custom output targets are supported:
- File output (`--out path/to/file`)
- Stdout (default)
- Built-ins for JSON, CSV, Parquet, JUnit, webhook, Slack, Teams, email, S3, and Prometheus
- Custom plugins via extension API

---

## Extensibility

### Custom metrics

```python
import polars as pl

from heldtospec.registry import register


@register
def my_metric(lf: pl.LazyFrame) -> float:
    """My custom quality metric."""
    return lf.collect().height / 1000
```

### Custom data loaders

```python
import polars as pl

from heldtospec.ingest import register_loader


@register_loader([".custom"])
def load_custom(path: str) -> pl.LazyFrame:
    # Custom loading logic
    return pl.scan_csv(path)
```

### Custom output plugins

```python
from typing import Any

from heldtospec import ValidationResult
from heldtospec.output import OutputTarget, register_output


@register_output("my_output")
class MyOutput(OutputTarget):
    def write(self, result: ValidationResult, config: dict[str, Any]) -> None:
        # Custom output logic
        pass
```

---

## Performance features

| Feature | Description |
|---------|-------------|
| **Lazy Evaluation** | Data loaded only when needed |
| **Streaming** | Request Polars' streaming execution engine for supported plans |
| **Parallel Execution** | Multi-process execution for independent analysis work |
| **Column Pruning** | Explicit source-column selection participates in projection pushdown |
| **Predicate Pushdown** | Filter early in the pipeline |
| **Schema Caching** | Cache file schemas for repeated access |

### Memory optimization

- Prefer Parquet format for large files
- Use `scope: each_column` for column-independent metrics
- Enable streaming mode for datasets larger than memory

---

## Developer experience

### Testing support

| Feature | Description |
|---------|-------------|
| `--validate` / `--dry-run` | Validate the config and data references without executing metrics |
| `--plan` | Preview execution plan |
| Fixtures | Test fixtures in `tests/conftest.py` |
| Property Tests | Hypothesis-based property testing |

### Debugging

| Feature | Description |
|---------|-------------|
| `-v` / `-vv` / `-vvv` | Verbose logging levels |
| `HELDTOSPEC_LOG_LEVEL` | Environment-based log level |
| Error Suggestions | "Did you mean?" for typos |
| Stack Traces | Full traces with `--verbose` |

### CI/CD integration

| Exit Code | Meaning |
|-----------|---------|
| 0 | Success, all checks passed |
| 1 | Configuration error |
| 2 | Data loading or ingest error |
| 3 | Threshold violation |
| 4 | Metric execution error |
| 5 | Unexpected internal error |
| 6 | Partial success under degradation mode |
| 7 | Plugin error |
| 8 | Timeout |
| 9 | Cancellation |

---

## Installation options

```bash
# Core
python -m pip install heldtospec

# With database support
python -m pip install "heldtospec[db]"

# With Excel support
python -m pip install "heldtospec[excel]"

# All optional features in the core distribution
python -m pip install "heldtospec[all]"

# ML and LLM metrics: not on PyPI; install from a clone of the repository
python -m pip install ./packages/heldtospec-ml
python -m pip install ./packages/heldtospec-llm
```

---

## Version history

| Version | Status | Notes |
|---------|--------|-------|
| 0.4.0 | Current | First public release |

---

## See also

- [Getting Started](GETTING_STARTED.md) – Quick start guide
- [Configuration Reference](CONFIG_REFERENCE.md) – Full YAML schema
- [Metrics Reference](METRICS.md) – All built-in metrics
- [Custom Metrics](CUSTOM_METRICS.md) – Writing custom metrics
- [Performance Guide](PERFORMANCE.md) – Optimization tips
