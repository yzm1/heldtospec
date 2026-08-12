# Welcome to Quivra

**Declarative Data Quality Validation with Polars**

Quivra is a modern, high-performance data quality validation framework built on Polars. Define your validation rules in YAML, and let Quivra handle the rest.

## Why Quivra?

- **⚡ Lightning Fast** - Built on Polars for unmatched performance
- **📋 Declarative** - Define validations in simple YAML files
- **🔌 Extensible** - Custom metrics, sources, and outputs via plugins
- **🎯 Type-Safe** - Strong typing with Pydantic models
- **🚀 Production-Ready** - Used in CI/CD, data pipelines, and ETL workflows

## Quick Start

```bash
# Install
pip install quivra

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
    scope: column
    strategy_options:
      column: "revenue"
    checks: [null_rate, mean, stddev]
    thresholds:
      null_rate:
        max: 0.01  # <1% nulls allowed
      mean:
        min: 1000  # Minimum average revenue
EOF

# Run validation
quivra -c config.yaml --validate
```

## Key Features

### 🎯 Comprehensive Metrics Library

- **Statistical**: mean, median, stddev, min, max, entropy, skewness, kurtosis
- **Null Analysis**: null rate, completeness, null patterns
- **String Validation**: email format, URL format, regex patterns, length checks
- **Temporal**: freshness checks, gap detection, date ranges
- **Cross-Table**: referential integrity, orphan detection, join quality
- **Custom**: Easily add your own metrics

### 📦 Multiple Data Sources

- **Local Files**: CSV, TSV, Parquet, JSON, JSONL, Excel (xlsx/xls), XML
- **Databases**: PostgreSQL, MySQL, SQLite, DuckDB via ConnectorX
- **Cloud Storage**: S3, GCS, Azure Blob (via fsspec)
- **Data Lakehouses**: Delta Lake, Apache Iceberg, Apache Hudi
- **Custom**: Implement your own data source connectors

### 🔄 Flexible Output Formats

- JSON, YAML, JUnit XML (CI integration)
- Parquet streams (for pipelines)
- Custom output plugins (Slack, DataDog, etc.)

### 🧩 Plugin Ecosystem

Extend Quivra with:

- **Custom Metrics** - Domain-specific validation logic
- **Data Sources** - New file formats or databases
- **Output Plugins** - Send results anywhere

## Use Cases

- **Data Quality Gates** - Fail fast in CI/CD pipelines
- **ETL Validation** - Verify data transformations
- **Monitoring** - Track data quality over time
- **Compliance** - Ensure data meets regulatory requirements
- **Observability** - Integrate with OpenTelemetry, Prometheus

## Documentation

- [Getting Started](GETTING_STARTED.md) - Complete tutorial
- [Configuration Reference](CONFIG_REFERENCE.md) - YAML schema
- [Metrics Library](METRICS.md) - Built-in validation metrics
- [CLI Reference](CLI.md) - Command-line interface
- [API Reference](api/core.md) - Programmatic usage
- [Examples](examples.md) - Real-world configurations

## Community

- [GitHub Repository](https://github.com/yzm1/quivra) - Source code and issues
- [Contributing Guide](CONTRIBUTING.md) - How to contribute
- [Code of Conduct](CODE_OF_CONDUCT.md) - Community guidelines

## License

Quivra is open-source software released under the [Apache 2.0 License](LICENSE).

---

**Ready to get started?** Check out the [Getting Started Guide](GETTING_STARTED.md) or explore [example configurations](examples.md).
