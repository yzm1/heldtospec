# Quivra  

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org/)
[![Status](https://img.shields.io/badge/status-development-orange)](https://github.com/yourusername/quivra)

*Aim fast. Measure true.*

> **Quivra** bundles every file, join, and metric you need into one lightning-fast quality-scoring pipeline—powered by [Polars](https://www.pola.rs/) and declared in plain YAML. (Version 0.2.0+)

---

## Why Quivra?

| What you get | How it helps |
|--------------|--------------|
| **One-file config** | Swap data sources or metrics without touching Python. |
| **Lazy, columnar engine** | Handles multi-GB CSV/JSON on a laptop using Polars + Apache Arrow. |
| **Extensible plug-ins** | Add a new quality metric with `@register`—no core patching. |
| **Flexible Data View Strategies** | Slice and dice your data for various analyses: global column checks, grouped iterative analysis, horizontal slices (per-column or aggregate), and predictor-target correlations. |
| **Solid logs & dry-run validation** | Catch schema mistakes and configuration errors before you wait for compute. |
| **Apache 2.0-licensed & lightweight** | Zero vendor lock-in, install via `pip` in under 10 s. |

---

## Supported Data Sources

- **Local Files**: CSV, JSON, Parquet
- **Remote Files**: S3, HTTP/HTTPS (via Polars)
- **Databases**: PostgreSQL (via `connectorx`, requires `quivra[db]`)

### Database Support

To use database sources, install with the `db` extra:
```bash
pip install "quivra[db]"
```

Configure a database source in your YAML:
```yaml
data_sources:
  - name: my_db_source
    files:
      - alias: users
        path: "postgresql://user:password@localhost:5432/mydb"
        query: "SELECT * FROM users WHERE active = true"
```

### Remote File Support (S3, HTTP)

Quivra supports reading files directly from S3 or HTTP(S) URLs using Polars' built-in capabilities.

**S3 Configuration:**
To read from S3 (`s3://bucket/key`), ensure your environment is configured with AWS credentials. Polars uses the `aws-sdk-rust` default credential chain.

Set environment variables before running Quivra:
```bash
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
export AWS_REGION=us-east-1
# Optional:
# export AWS_SESSION_TOKEN=your_session_token
```

**Example Config:**
```yaml
data_sources:
  - name: cloud_data
    files:
      - alias: remote_csv
        path: "s3://my-bucket/data/file.csv"
      - alias: public_data
        path: "https://example.com/data.parquet"
```

## Extending Quivra

Quivra is designed to be extensible. You can add support for custom file formats using plugins.

- **Custom Data Loaders**: See [docs/plugins.md](docs/plugins.md) for instructions on how to create and register custom file loaders.

---

## Quick-start (5 minutes)

```bash
# 1. Install
pip install quivra

# Or, from source (dev):
# git clone https://github.com/yzm1/quivra.git && cd quivra
# pip install -e .

# 2. Create a sample data file (e.g., data/my_data.csv)
# id,group,value
# 1,A,10
# 2,A,12
# 3,B,100

# 3. Create a configuration (e.g., my_config.yaml)
# See "Minimal Config" below.

# 4. Run Quivra
quivra -c my_config.yaml

# Optional: validate config only (no execution)
# quivra -c my_config.yaml --validate
```

For a fuller walkthrough (thresholds, formats, S3/HTTP tips), see docs/GETTING_STARTED.md.

You’ll see a tidy Markdown table like (example output):

```markdown
| analysis_task   | column   | metric                   |   value |
|:----------------|:---------|:-------------------------|--------:|
| basic_checks    | id       | column_null_percentage   |       0 |
| basic_checks    | group    | column_null_percentage   |       0 |
| basic_checks    | value    | column_null_percentage   |       0 |
| stability_check | value    | cross_run_output_stability | { ... } |
```

---
## Example Configurations

### Example 1: Local CSV with Basic Metrics

```yaml
# example_csv.yaml
data_sources:
  - name: sales_data
    files:
      - alias: sales
        path: "data/sales.csv"

analysis_tasks:
  - task_id: basic_checks
    data_source: sales_data
    data_view_strategy: column_global
    metrics:
      - column_null_percentage
      - column_mean
      - column_std
    thresholds:
      column_null_percentage: 0.05  # Alert if >5% nulls
```

Run: `quivra -c example_csv.yaml --out results.csv`

### Example 2: Local Parquet with Column Slicing

```yaml
# example_parquet.yaml
data_sources:
  - name: timeseries_features
    files:
      - alias: features
        path: "data/model_features.parquet"

analysis_tasks:
  - task_id: feature_slice_analysis
    data_source: timeseries_features
    data_view_strategy: slice_aggregate
    strategy_options:
      column_range: "feature_1,feature_10"  # Analyze columns feature_1 through feature_10
    metrics:
      - slice_mean
      - slice_std
    thresholds:
      slice_mean: [0.0, 100.0]  # Warn if mean outside range
```

Run: `quivra -c example_parquet.yaml`

### Example 3: S3 Remote File with AWS Credentials

```bash
# Set AWS credentials first
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
export AWS_REGION=us-east-1
```

```yaml
# example_s3.yaml
data_sources:
  - name: production_logs
    files:
      - alias: logs
        path: "s3://my-company-data/logs/2024/production.parquet"

analysis_tasks:
  - task_id: log_completeness
    data_source: production_logs
    data_view_strategy: column_global
    metrics:
      - column_null_percentage
      - column_unique_count
    thresholds:
      column_null_percentage: 0.01  # Production data should be near-complete
```

Run: `quivra -c example_s3.yaml --out s3_results.csv`

**Note:** S3 URLs also support query parameters (e.g., `s3://bucket/file.parquet?version=2`), which Quivra handles transparently.

---
## Key Concepts (v0.6.0+)

| Term | Description |
|------|-----------|
| **Data Source Definition** (`data_sources`) | A logical table defined in your YAML, built by loading and optionally joining one or more source files (CSV, JSON). |
| **Analysis Task** (`analysis_tasks`) | A specific analysis to perform. It links a `DataSourceDefinition` with a `DataViewStrategy` and a set of metrics. |
| **Data View Strategy** (`data_view_strategy` in an Analysis Task) | Defines *how* data from the source is sliced, grouped, or prepared before metrics are applied. Examples: `column_global`, `grouped_column_iterative`, `slice_aggregate`. |
| **Strategy Options** (`strategy_options` in an Analysis Task) | A dictionary of parameters specific to the chosen `data_view_strategy` (e.g., `id_col` for `grouped_column_iterative`, or `column_range` for slice strategies). |
| **Metric** | A Python callable (function or class instance) that takes a Polars LazyFrame (or specific structure for some strategies) and returns a result (scalar, dict, list). Registered via `@register`. Metrics can declare `requires_capabilities` to ensure compatibility with view strategies. |
| **Capability** (`ViewCapability`) | A feature or characteristic of the data slice that a View Strategy provides (e.g., `ITERATES_OVER_COLUMNS`, `PROVIDES_AGGREGATE_SLICE`). Metrics declare capabilities they require. |


---

## Minimal Config (`example.yaml` for v0.6.0+)

```yaml
# example.yaml
# Ensure 'data/intermediate.csv' and 'data/final.json' exist relative to where you run Quivra.

data_sources:
  - name: fusion_demo
    files:
      - alias: mid
        path: data/intermediate.csv # Example content: item,iteration,score_A,score_B
        cols: [item, iteration, score_A, score_B]
      - alias: fin
        path: data/final.json       # Example content: item_id,final_metric_N2
        cols: [item_id, final_metric_N2]
        rename: {item_id: item} # Ensure join key 'item' matches
    join:
      - {left: mid.item, right: fin.item, how: inner}

analysis_tasks:
  - name: convergence_analysis
    dataset: fusion_demo # Alias for data_source_name
    view: grouped_column_iterative # Alias for data_view_strategy
    strategy_options:
      id_col: "item"
      order_col: "iteration"
    default_metrics: [column_null_percentage] # Applied to all columns in each group
    column_metrics:
      - cols: ["^score_.*$"] # Regex for score_A, score_B
        metrics: [cross_run_output_stability] # Needs grouped, ordered data

  - name: correlation_study
    dataset: fusion_demo
    view: predictor_target_correlation
    strategy_options:
      predictor_cols: [score_A, score_B] 
      target_cols: [final_metric_N2]
    default_metrics: [pearson_r] # Assumes pearson_r metric is registered
```

Run:

```bash
python -m quivra -c example.yaml --out report.csv
```

---

## CLI Cheatsheet

| Command | What it does |
|---------|--------------|
| `python -m quivra -c cfg.yaml` | Execute pipeline, print table to console. |
| `--out results.csv` | Write results to a CSV file. |
| `--validate-only`   | Parse YAML, build data source DAGs, validate strategy options and metric capabilities, but do not run metrics. |
| `--list-metrics`    | Show every registered metric, its description, and required capabilities. |
| `--log-level DEBUG` | Verbose logging for troubleshooting. |
| `--version`         | Display Quivra version. |
| `--build-config`    | Start interactive YAML configuration builder (experimental). |


---

## Adding Your Own Metric

1.  Create a Python file (e.g., `my_company_metrics/custom_checks.py`).
2.  Define your metric as a class or function.
3.  Decorate it with `@register` from `quivra.registry`.
4.  (Recommended) Add a `requires_capabilities: set[ViewCapability]` attribute to your metric class/function.
5.  Ensure this module/package is importable (e.g., in `PYTHONPATH` or installed).
6.  Specify the package in your Quivra YAML under `metric_packages` or use entry points.

```python
# my_company_metrics/custom_checks.py
import polars as pl
from quivra.registry import register
from quivra.capabilities import ViewCapability # Import capabilities
from typing import Set

@register
class MyCustomRowCount:
    name = "my_custom_row_count"
    # This metric can operate on any slice where it just needs to count rows.
    # If it iterates columns, it would need ITERATES_OVER_COLUMNS.
    # If it expects the full data source, it might require PROVIDES_FULL_DATASOURCE.
    requires_capabilities: Set[ViewCapability] = { 
        ViewCapability.PROVIDES_FULL_DATASOURCE, 
        ViewCapability.PROVIDES_AGGREGATE_SLICE 
    } # Example: works on full data or an aggregate slice

    def __call__(self, df: pl.LazyFrame) -> int:
        return df.collect().height

# In your Quivra YAML:
# metric_packages:
#  - my_company_metrics 
#  - my_company_metrics.custom_checks # More specific if needed
```

---

## Data View Strategies & Their Options

Quivra uses different strategies to prepare data for your metrics. You specify these in an `AnalysisTask` under `data_view_strategy` (or `view`), and provide parameters under `strategy_options`.

| Strategy Name (`data_view_strategy`) | Description & Key Capabilities | Required `strategy_options` |
|--------------------------------------|--------------------------------|-----------------------------|
| `column_global`                      | Applies metrics to each column globally across all rows. (Caps: `PROVIDES_FULL_DATASOURCE`, `ITERATES_OVER_COLUMNS`) | None |
| `grouped_column_iterative`           | Groups data by `id_col`, orders by `order_col` within groups, then applies metrics per column. (Caps: `ACCEPTS_DATASOURCE_GROUPING`, `ACCEPTS_DATASOURCE_ORDERING`, `ITERATES_OVER_COLUMNS`) | `id_col`, `order_col` |
| `slice_column_iterative`             | Selects a horizontal range of columns (`column_range`). Metrics are then applied *iteratively to each individual column* within that slice. (Caps: `ACCEPTS_COLUMN_RANGE_SLICING`, `ITERATES_OVER_COLUMNS`) | `column_range` (e.g., "start_col,end_col") |
| `slice_aggregate`                    | Selects a horizontal range of columns (`column_range`). Metrics are applied *once to the entire multi-column slice*. (Caps: `ACCEPTS_COLUMN_RANGE_SLICING`, `PROVIDES_AGGREGATE_SLICE`) | `column_range` |
| `predictor_target_correlation`       | Analyzes relationships between `predictor_cols` and `target_cols`, optionally grouped by `group_by_cols`. (Caps: `PROVIDES_PREDICTOR_TARGET_PAIR`, `ACCEPTS_DATASOURCE_GROUPING`) | `predictor_cols`, `target_cols`. Optional: `group_by_cols`. |

---

## Migration Guide

### Upgrading from v0.1 to v0.2

Version 0.2 introduces simplified view strategy names.
- `slice_column_iterative` -> `columns`
- `grouped_column_iterative` -> `grouped`
- `slice_aggregate` -> `aggregate`

You can automatically migrate your configuration files using the CLI:

```bash
quivra --migrate-config old_config.yaml
```

This will update the file in-place. To preview changes without saving, use `--validate` (dry-run):

```bash
quivra --migrate-config old_config.yaml --validate
```

---

## Documentation

*   [Getting Started](docs/GETTING_STARTED.md): Setup and first steps.
*   [Configuration Reference](docs/CONFIG_REFERENCE.md): Detailed YAML schema.
*   [Custom Metrics](docs/CUSTOM_METRICS.md): How to write your own metrics.
*   [Performance Guide](docs/PERFORMANCE.md): Optimization tips.
*   [Plugin System](docs/plugins.md): Adding custom data loaders.
*   [Architecture Decisions](docs/ADR/): Key design choices.

## Contributing

1.  Fork & `git clone`
2.  `pip install -e ".[dev]"`  
3.  `pytest` – ensure all tests pass.
4.  Submit a PR; small, focused changes are reviewed fastest.

We use **Ruff** for formatting and linting. Pre-commit hooks can help automate this.

---

## Credits

**Quivra** is developed and maintained by **Yali Zak-Malkin** (yalizakmalkin@gmail.com).

*   GitHub: [yzm1](https://github.com/yzm1)
*   LinkedIn: [yzm-sw](https://www.linkedin.com/in/yzm-sw/)

Special thanks to the open-source community and the Polars team for their excellent work.

## License

Quivra is distributed under the **Apache License 2.0**.  
You may freely use, modify, and distribute it—commercially or otherwise—provided you comply with the terms in `LICENSE` and keep the accompanying `NOTICE` file.

**Tip:** add `# SPDX-License-Identifier: Apache-2.0` to new source files.

---

*© 2025-2026 — Quivra project.*
