# Examples

This page provides links to example configurations and use cases.

## Quick Start Examples

- **[Basic Example](../examples/example.yaml)** - Simple CSV validation
- **[CI Gates Example](../examples/ex_ci_gates.yaml)** - Using Quivra in CI/CD
- **[Cross-Format Join](../examples/ex_cross_format_join.yaml)** - Joining CSV and Parquet

## Advanced Examples

- **[Custom Metrics](../examples/ex_custom_metrics.yaml)** - Using custom validation logic
- **[Custom Outputs](../examples/ex_custom_outputs.yaml)** - Custom result formatters
- **[Parameterized Metrics](../examples/ex_parameterized.yaml)** - Dynamic metric configuration
- **[S3 Parquet](../examples/ex_s3_parquet.yaml)** - Validating remote S3 data

## Feature-Specific Examples

- **[Expression Checks](../examples/ex_expr_checks.yaml)** - Complex validation expressions
- **[Join Quality](../examples/ex_join_quality.yaml)** - Referential integrity checks
- **[JSONL Validation](../examples/ex_jsonl.yaml)** - JSON Lines format support

## Real-World Scenarios

See [examples/real-world/](../examples/real-world/) for production-ready configurations:

- E-commerce order validation
- Financial transaction checks
- IoT sensor data quality
- Healthcare records validation

## Running Examples

```bash
# Clone the repository
git clone https://github.com/yzm1/quivra.git
cd quivra

# Install Quivra
pip install -e .

# Run an example
quivra -c examples/example.yaml --validate

# Run with verbose output
quivra -c examples/ex_ci_gates.yaml --validate -v
```

## Example Template

```yaml
version: "v0.2"

sources:
  - name: my_data
    files:
      - alias: data
        path: "data/*.csv"

validate:
  - name: check_completeness
    dataset: my_data
    scope: column
    strategy_options:
      column: "id"
    checks:
      - null_rate
    thresholds:
      null_rate:
        max: 0.01  # Allow <1% nulls
```

## See Also

- [Getting Started Guide](GETTING_STARTED.md) - Step-by-step tutorial
- [Configuration Reference](CONFIG_REFERENCE.md) - Complete YAML schema
- [GitHub Examples Directory](https://github.com/yzm1/quivra/tree/main/examples)
