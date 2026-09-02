# Examples

This page provides links to example configurations and use cases.

## Quick Start Examples

- **[Basic Example](https://github.com/yzm1/heldtospec/blob/main/examples/example.yaml)** - Simple CSV validation
- **[CI Gates Example](https://github.com/yzm1/heldtospec/blob/main/examples/ex_ci_gates.yaml)** - Using HeldToSpec in CI/CD
- **[Cross-Format Join](https://github.com/yzm1/heldtospec/blob/main/examples/ex_cross_format_join.yaml)** - Joining CSV and nested JSON

## Advanced Examples

- **[Custom Metrics](https://github.com/yzm1/heldtospec/blob/main/examples/ex_custom_metrics.yaml)** - Using custom validation logic
- **[Custom Outputs](https://github.com/yzm1/heldtospec/blob/main/examples/ex_custom_outputs.yaml)** - Custom result formatters
- **[Parameterized Metrics](https://github.com/yzm1/heldtospec/blob/main/examples/ex_parameterized.yaml)** - Dynamic metric configuration
- **[S3 Parquet](https://github.com/yzm1/heldtospec/blob/main/examples/ex_s3_parquet.yaml)** - Validating remote S3 data

## Feature-Specific Examples

- **[Expression Checks](https://github.com/yzm1/heldtospec/blob/main/examples/ex_expr_checks.yaml)** - Complex validation expressions
- **[Join Quality](https://github.com/yzm1/heldtospec/blob/main/examples/ex_join_quality.yaml)** - Referential integrity checks
- **[JSONL Validation](https://github.com/yzm1/heldtospec/blob/main/examples/ex_jsonl.yaml)** - JSON Lines format support

## Real-World Scenarios

See [examples/real-world/](https://github.com/yzm1/heldtospec/tree/main/examples/real-world) for complete configurations:

- E-commerce order validation
- Financial transaction checks
- IoT sensor data quality
- Healthcare records validation

## Running Examples

```bash
# Clone the repository
git clone https://github.com/yzm1/heldtospec.git
cd heldtospec

# Install HeldToSpec
pip install -e .

# Run an example
heldtospec -c examples/example.yaml

# Run with verbose output
heldtospec -c examples/ex_ci_gates.yaml -v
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
    scope: each_column
    column_metrics:
      - cols: [id]
        metrics: [column_null_percentage]
    column_thresholds:
      id:
        column_null_percentage:
          max: 1.0  # Allow at most 1% nulls
```

## See Also

- [Getting Started Guide](GETTING_STARTED.md) - Step-by-step tutorial
- [Configuration Reference](CONFIG_REFERENCE.md) - Complete YAML schema
- [GitHub Examples Directory](https://github.com/yzm1/heldtospec/tree/main/examples)
