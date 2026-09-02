<p align="center">
  <img src="docs/assets/brand/heldtospec-mark.svg" width="96" alt="HeldToSpec logo">
</p>

<h1 align="center">HeldToSpec</h1>

<p align="center">
  <strong>Define what good data looks like. Hold every run to it.</strong>
  <br>
  Open-source data quality gates for Python pipelines.
</p>

<p align="center">
  <a href="https://opensource.org/licenses/Apache-2.0"><img alt="Apache 2.0 license" src="https://img.shields.io/badge/License-Apache_2.0-4355E5.svg"></a>
  <a href="https://github.com/yzm1/heldtospec/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/yzm1/heldtospec/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://www.python.org/"><img alt="Python 3.10 through 3.14" src="https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13%20%7C%203.14-4355E5"></a>
  <a href="https://github.com/yzm1/heldtospec"><img alt="Development status" src="https://img.shields.io/badge/status-development-E5A329"></a>
</p>

HeldToSpec turns version-controlled YAML into explainable pass/fail decisions.
Run the same rules on a laptop, in CI, or from an orchestrator—without sending
data to a hosted HeldToSpec control plane. Polars powers supported lazy and
columnar execution paths.

It is built for the gap between scattered dataframe assertions and a full data
observability platform: more structure around the decision, without another
service to operate.

> HeldToSpec is pre-1.0 software under active development. Install it from source
> using the quick start below and expect compatibility changes to be documented
> in the [changelog](CHANGELOG.md). No public package release has been
> published yet.

---

## Quick-start (5 minutes)

```bash
# 1. Install from source
git clone https://github.com/yzm1/heldtospec.git
cd heldtospec
pip install -e .

# 2. Create a config file (my_config.yaml)
```

```yaml
# my_config.yaml
sources:
  - name: my_data
    files:
      - alias: main
        # Included in the source checkout, so this example runs as written.
        path: examples/infer/data.csv

validate:
  - name: quality_checks
    dataset: my_data
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
      - column_uniqueness_percentage
    thresholds:
      column_null_percentage:
        max: 0.0
```

```bash
# 3. Run HeldToSpec
heldtospec -c my_config.yaml
```

This spec requires every checked column to contain no null values. The default
table explains what HeldToSpec measured; a threshold violation and the process
exit code express the overall pass/fail decision.

For more details, see [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md).

---

## The gap between a check and a platform

Data checks are easy to start and surprisingly expensive to operationalize.
Each script eventually needs configuration, repeatable execution, stable exit
behavior, structured output, and useful failure evidence. A hosted platform
solves a broader problem, but can be more machinery than a local batch gate
needs. HeldToSpec focuses on that enforcement layer:

| Principle | HeldToSpec makes it concrete |
|-----------|------------------------------|
| **Review the rule** | Put sources, scopes, checks, thresholds, and outputs in version-controlled YAML. |
| **Run one definition** | Use the same planner, evaluator, result model, and exit semantics through the CLI and Python API. |
| **Understand the decision** | Emit measurements, violations, and structured results instead of a bare boolean. |

“Spec” has two concrete forms in HeldToSpec. A **validation configuration**
defines an executable metric-and-threshold pipeline. A [**data
contract**](docs/CONTRACTS.md) defines dataset schema, constraints, ownership,
consumers, and selected service-level checks, then maps supported declarations
to executable validation. They are separate artifacts for separate workflows;
both are reviewable YAML.

## What makes it practical

| What you get | How it helps |
|--------------|--------------|
| **Reviewable definitions** | Change quality policy without burying it in application code or CI glue. |
| **Automation contract** | Gate a job with documented exit codes and consume versioned structured results. |
| **Local-first operation** | Keep execution and data in infrastructure you control; no hosted service is required. |
| **Polars-powered engine** | Use lazy, columnar execution on supported file and metric paths. |
| **Python extension points** | Add metrics, sources, scopes, hooks, and outputs without patching core. |

## Is HeldToSpec a fit?

HeldToSpec is designed for data engineers who own reliable Python batch
pipelines. It fits when reviewable YAML, single-host execution,
machine-readable results, and Python extension points match your workflow. It
is not a transformation engine, catalog, scheduler, distributed compute
engine, or continuous stream processor.

See [Choosing HeldToSpec](docs/CHOOSING_HELDTOSPEC.md) for the tradeoffs, alternative
operating models, and current limitations. Benchmark claims are scoped by the
[published methodology and machine-readable baselines](benchmarks/README.md),
not presented as guarantees for every dataset or host.

## Supported environment

HeldToSpec supports Python 3.10 through 3.14. Linux is the primary CI platform;
Windows and macOS endpoint jobs run manually while the repository is private
and automatically once it is public. Optional connectors require their
documented extras and external services. See the
[maintenance policy](docs/MAINTENANCE.md) for version and deprecation rules.

---

## IDE Support

HeldToSpec provides **IntelliSense and autocomplete** for YAML config files in VS Code:

- **Autocomplete**: Press `Ctrl+Space` to see available config options
- **Validation**: Real-time error detection with red squiggles
- **Tooltips**: Hover over keys to see descriptions
- **Schema**: Located at `docs/heldtospec-config-schema.json`

To enable in VS Code, install the [YAML extension](https://marketplace.visualstudio.com/items?itemName=redhat.vscode-yaml). The schema is automatically mapped to `*.yaml` files in the `examples/` directory and any file matching `**/config.yaml` or `**/heldtospec*.yaml`.

---

## Supported Data Sources

- **Local Files**: CSV, TSV, JSON, JSONL/NDJSON, Parquet, Arrow/Feather, Avro, Excel (requires `heldtospec[excel]`), YAML, TOML, XML (requires `heldtospec[xml]`), SQLite (requires `heldtospec[db]` for speed)
- **Table Formats**: Delta Lake (requires `heldtospec[delta]`), Apache Iceberg (requires `heldtospec[iceberg]`), DuckDB (requires `heldtospec[duckdb]`)
- **Remote Files**: S3, HTTP/HTTPS (via Polars)
- **Databases**: PostgreSQL, MySQL, SQLite, and more (via `connectorx`, requires `heldtospec[db]`)

### Database Support

```bash
pip install -e ".[db]"
```

```yaml
sources:
  - name: db_source
    files:
      - alias: users
        connection_uri: "postgresql://user:pass@localhost:5432/mydb"
        query: "SELECT * FROM users WHERE active = true"
```

### Excel Support

```bash
pip install -e ".[excel]"
```

```yaml
sources:
  - name: excel_source
    files:
      - alias: sales_data
        path: "data/sales.xlsx"
        # Reads the first sheet by default
```

### Remote File Support (S3, HTTP)

```bash
export AWS_ACCESS_KEY_ID=your_key
export AWS_SECRET_ACCESS_KEY=your_secret
export AWS_REGION=us-east-1
```

```yaml
sources:
  - name: remote_data
    files:
      - alias: s3_file
        path: "s3://my-bucket/data/file.parquet"
      - alias: http_file
        path: "https://example.com/data.csv"
```

---

## Key Concepts

| Term | Description |
|------|-------------|
| **sources** | Data source definitions—load and optionally join CSV, JSON, Parquet, or database tables. |
| **validate** | Analysis tasks that apply metrics to your data sources. |
| **scope** | How data is sliced for analysis, including `each_column`, `per_group`, `table`, `column_range`, and `correlation`. |
| **checks** | List of metrics to run (e.g., `row_count`, `column_null_percentage`). |

---

## Example Configurations

### Basic: Per-Column Quality Checks

```yaml
sources:
  - name: sales
    files:
      - alias: data
        path: data/sales.csv

validate:
  - name: basic_quality
    dataset: sales
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
      - column_mean
    thresholds:
      # column_null_percentage is reported on a 0-100 scale, and thresholds
      # take a mapping (min/max/eq), not a bare number.
      column_null_percentage:
        max: 5.0  # Fail if >5% nulls
```

### Grouped Analysis

```yaml
sources:
  - name: timeseries
    files:
      - alias: metrics
        path: data/metrics.csv

validate:
  - name: stability_per_entity
    dataset: timeseries
    scope: per_group
    strategy_options:
      group_by: entity_id
      order_by: timestamp
    checks:
      - column_null_percentage
      - cross_run_output_stability
```

### Multi-File Join

```yaml
sources:
  - name: joined_data
    files:
      - alias: orders
        path: data/orders.csv
      - alias: customers
        path: data/customers.csv
    join:
      - left: orders.customer_id
        right: customers.id
        how: inner

validate:
  - name: join_quality
    dataset: joined_data
    scope: each_column
    checks:
      - row_count
      - duplicate_row_count
```

### Correlation Analysis

```yaml
validate:
  - name: feature_correlation
    dataset: my_data
    scope: correlation
    strategy_options:
      predictor_cols: [feature_a, feature_b]
      target_cols: [outcome]
    checks:
      - pearson_r
```

---

## Scopes Reference

| Scope | Description | Required Options |
|-------|-------------|------------------|
| `each_column` | Apply metrics to each column independently | None |
| `per_group` | Group by a column, order within groups, then apply metrics | `group_by`, `order_by` |
| `table` | Apply metrics to the full table, or an optional selected column range | None |
| `column_range` | Apply metrics to each column in a specified range | `column_range` |
| `correlation` | Analyze predictor-target relationships | `predictor_cols`, `target_cols` |
| `each_row` | Evaluate compatible row-oriented metrics | None |
| `sampled` | Evaluate a deterministic row sample | `n` or `fraction` |
| `partitioned` | Evaluate each value partition independently | `partition_by` |
| `windowed` | Evaluate ordered time windows | `timestamp_col`, `window_size` |

---

## CLI Reference

```bash
heldtospec -c config.yaml                    # Run pipeline
heldtospec -c config.yaml --format csv --out results.csv  # Save to CSV (--out needs --format)
heldtospec -c config.yaml --validate         # Dry-run validation only
heldtospec --list-metrics                    # Show available metrics
heldtospec --version                         # Show version
heldtospec --build-config                    # Interactive config builder
```

---

## Adding Custom Metrics

```python
# my_metrics.py
import polars as pl
from heldtospec import MetricResult, register


@register
def my_custom_check(lf: pl.LazyFrame) -> MetricResult:
    """Calculate custom quality score."""
    df = lf.collect()
    return MetricResult(value=df.height / 1000)


# Or as a class:
@register
class MyMetric:
    name = "my_metric"

    def __call__(self, lf: pl.LazyFrame) -> MetricResult:
        return MetricResult(value=lf.collect().height)
```

Reference in your config:

```yaml
metric_packages:
  - my_metrics

validate:
  - name: custom_analysis
    dataset: my_data
    scope: each_column
    checks:
      - my_custom_check
      - my_metric
```

---

## Extending HeldToSpec

- **Custom Data Loaders**: See [docs/plugins.md](docs/plugins.md) for custom file format support.
- **Custom Metrics**: See [docs/CUSTOM_METRICS.md](docs/CUSTOM_METRICS.md) for advanced metric development.

---

## Documentation

- [Getting Started](docs/GETTING_STARTED.md): Setup and first steps
- [Choosing HeldToSpec](docs/CHOOSING_HELDTOSPEC.md): Fit, non-goals, tradeoffs, and alternatives
- [Brand Guide](docs/BRAND.md): Positioning, voice, naming, logo assets, and color
- [Configuration Reference](docs/CONFIG_REFERENCE.md): Complete YAML schema
- [Built-in Metrics](docs/METRICS.md): Complete list of built-in metrics
- [Custom Metrics](docs/CUSTOM_METRICS.md): Writing your own metrics
- [Performance Guide](docs/PERFORMANCE.md): Optimization tips
- [Benchmark Methodology](benchmarks/README.md): Workloads, baselines, and regression rules
- [Privacy and Network Access](docs/PRIVACY.md): Telemetry policy and opt-in network behavior
- [Maintenance Policy](docs/MAINTENANCE.md): Supported versions and deprecation policy
- [Development and Architecture](docs/DEVELOPMENT.md): Runtime design and contributor workflow
- [Plugin System](docs/plugins.md): Custom data loaders
- [Debugging Guide](docs/DEBUGGING.md): Troubleshooting common issues

---

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the full
development setup, required checks, compatibility expectations, and pull-request
process.

We use **Ruff** for formatting and linting.

---

## Community and project policies

- [Support](SUPPORT.md)
- [Contributing](CONTRIBUTING.md)
- [Governance](GOVERNANCE.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security](SECURITY.md)
- [Citation](CITATION.cff)

---

## Credits

**HeldToSpec** is developed and maintained by **Yali Zak-Malkin** (yalizakmalkin@gmail.com).

- GitHub: [yzm1](https://github.com/yzm1)
- LinkedIn: [yzm-sw](https://www.linkedin.com/in/yzm-sw/)

---

## License

Apache License 2.0. See [LICENSE](LICENSE) for details.

*© 2025-2026 — HeldToSpec project.*
