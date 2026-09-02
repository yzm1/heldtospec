# Welcome to HeldToSpec

**Declarative Data Quality Validation with Polars**

HeldToSpec is a pre-1.0 Python CLI and library for reproducible data-quality checks
defined in YAML and executed locally with Polars.

## Why HeldToSpec?

- **⚡ Polars-native** - Lazy, columnar execution for data-quality workloads
- **📋 Declarative** - Define validations in simple YAML files
- **🔌 Extensible** - Custom metrics, sources, and outputs via plugins
- **🎯 Type-Safe** - Strong typing with Pydantic models
- **🚀 Automation-Friendly** - Numeric exit codes and machine-readable output for CI/CD and pipelines

## Quick Start

```bash
# Install from a source checkout
pip install -e .

# Create a configuration
cat > config.yaml <<EOF
version: "v0.2"

sources:
  - name: sales_data
    files:
      - alias: daily
        path: "sales_*.csv"

validate:
  - name: check_completeness
    dataset: sales_data
    scope: each_column
    column_metrics:
      - cols: [revenue]
        metrics: [column_null_percentage, column_mean, column_stddev]
    column_thresholds:
      revenue:
        column_null_percentage:
          max: 1.0  # At most 1% nulls
        column_mean:
          min: 1000  # Minimum average revenue
EOF

# Run validation
heldtospec -c config.yaml
```

## Key Features

### 🎯 Comprehensive Metrics Library

- **Statistical**: mean, median, standard deviation, min, max, entropy,
  skewness, and kurtosis
- **Null Analysis**: null counts, null percentage, and completeness
- **String Validation**: email format, URL format, regex patterns, length checks
- **Temporal**: freshness checks, gap detection, date ranges
- **Cross-Table**: referential integrity, orphan detection, join quality
- **Custom**: Easily add your own metrics

### 📦 Multiple Data Sources

- **Local Files**: CSV, TSV, Parquet, JSON, JSONL, Excel (xlsx/xls), XML
- **Databases**: PostgreSQL and MySQL via ConnectorX; SQLite and DuckDB files
  through dedicated loaders
- **Cloud Storage**: S3, GCS, Azure Blob (via fsspec)
- **Data Lakehouses**: Delta Lake and Apache Iceberg
- **Custom**: Implement your own data source connectors

### 🔄 Flexible Output Formats

- Rich terminal tables and Markdown
- JSON, CSV, Parquet, YAML, and JUnit XML (CI integration)
- Custom output plugins for additional reporting systems

### 🧩 Plugin Ecosystem

Extend HeldToSpec with:

- **Custom Metrics** - Domain-specific validation logic
- **Data Sources** - New file formats or databases
- **Output Plugins** - Send results anywhere

## Use Cases

- **Data Quality Gates** - Fail fast in CI/CD pipelines
- **ETL Validation** - Verify data transformations
- **Monitoring** - Track data quality over time
- **Compliance** - Ensure data meets regulatory requirements
- **Observability** - Export validation metrics in Prometheus format

## Documentation

- [Getting Started](GETTING_STARTED.md) - Complete tutorial
- [Choosing HeldToSpec](CHOOSING_HELDTOSPEC.md) - Fit, non-goals, and tradeoffs
- [Configuration Reference](CONFIG_REFERENCE.md) - YAML schema
- [Metrics Library](METRICS.md) - Built-in validation metrics
- [CLI Reference](CLI.md) - Command-line interface
- [API Reference](api/core.md) - Programmatic usage
- [Examples](examples.md) - Real-world configurations
- [Privacy and Network Access](PRIVACY.md) - Telemetry and network behavior
- [Maintenance Policy](MAINTENANCE.md) - Runtime and compatibility support

## Community

- [GitHub Repository](https://github.com/yzm1/heldtospec) - Source code and issues
- [Contributing Guide](https://github.com/yzm1/heldtospec/blob/main/CONTRIBUTING.md) - How to contribute
- [Code of Conduct](https://github.com/yzm1/heldtospec/blob/main/CODE_OF_CONDUCT.md) - Community guidelines

## License

HeldToSpec is open-source software released under the [Apache 2.0 License](https://github.com/yzm1/heldtospec/blob/main/LICENSE).

---

**Ready to get started?** Check out the [Getting Started Guide](GETTING_STARTED.md) or explore [example configurations](examples.md).
