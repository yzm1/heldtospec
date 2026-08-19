# Migrating from Great Expectations

This guide helps Great Expectations (GX) users migrate to Quivra for faster, simpler data validation.

## Why Migrate?

| Feature | Great Expectations | Quivra |
|---------|-------------------|--------|
| **Backend** | Pandas | Polars (5-10x faster) |
| **Configuration** | Python + JSON | Pure YAML |
| **Installation** | ~100+ dependencies | ~10 core dependencies |
| **Memory** | High (pandas copies) | Low (Polars zero-copy) |
| **Learning Curve** | Complex API | Simple YAML syntax |

## Quick Comparison

### Great Expectations Approach
```python
# Python code required
import great_expectations as gx

context = gx.get_context()
datasource = context.sources.add_pandas("my_datasource")
data_asset = datasource.add_dataframe_asset(name="orders")
batch_request = data_asset.build_batch_request(dataframe=df)

suite = context.add_expectation_suite("orders_suite")
validator = context.get_validator(
    batch_request=batch_request,
    expectation_suite_name="orders_suite"
)

validator.expect_column_values_to_not_be_null("order_id")
validator.expect_column_values_to_be_unique("order_id")
validator.expect_column_values_to_be_between("amount", min_value=0, max_value=10000)
validator.save_expectation_suite()

checkpoint = context.add_checkpoint("orders_checkpoint")
result = checkpoint.run()
```

### Quivra Approach
```yaml
# config.yaml
sources:
  - name: orders
    path: data/orders.parquet

checks:
  - name: orders_quality
    dataset: orders
    scope: each_column
    column_metrics:
      - cols: [order_id]
        metrics: [completeness, uniqueness]
      - cols: [amount]
        metrics:
          - name: value_range
            parameters: {min: 0, max: 10000}
```

```bash
# Run validation
quivra -c config.yaml
```

## Concept Mapping

| Great Expectations | Quivra | Notes |
|-------------------|--------|-------|
| **Context** | `RootConfig` | Configuration root |
| **Data Source** | `sources` | Data source definition |
| **Data Asset** | `sources[].path` | File path or URL |
| **Expectation Suite** | `checks` | Validation rules |
| **Expectation** | `metrics` | Individual check |
| **Validator** | `Evaluator` | Validation engine |
| **Checkpoint** | `quivra run` | CLI execution |
| **Data Docs** | Output formats | HTML/JSON/CSV reports |
| **Profiler** | (Planned) | Auto-generate config |

## Expectation Migration Table

### ✅ Fully Supported (Direct Mapping)

| GX Expectation | Quivra Metric | Example |
|----------------|---------------|---------|
| `expect_column_to_exist` | Built-in schema check | Automatic |
| `expect_column_values_to_not_be_null` | `completeness: 1.0` | 100% non-null |
| `expect_column_values_to_be_null` | `completeness: 0.0` | 100% null |
| `expect_column_values_to_be_unique` | `uniqueness: 1.0` | No duplicates |
| `expect_column_values_to_be_between` | `value_range` | Min/max bounds |
| `expect_column_values_to_be_in_set` | `enum_check` (`allowed_values` for a strict `max: 0`) | Enum check |
| `expect_column_values_to_not_be_in_set` | `forbidden_values` | Blocklist |
| `expect_column_values_to_match_regex` | `regex_match` | Pattern validation |
| `expect_column_value_lengths_to_be_between` | `string_length_range` | Length bounds |
| `expect_table_row_count_to_be_between` | `row_count_range` | Row count check |
| `expect_column_mean_to_be_between` | `column_mean` + threshold | Stats validation |
| `expect_column_median_to_be_between` | `column_median` + threshold | Stats validation |
| `expect_column_min_to_be_between` | `column_min` + threshold | Stats validation |
| `expect_column_max_to_be_between` | `column_max` + threshold | Stats validation |

### ⚠️ Partially Supported (Manual Conversion)

| GX Expectation | Quivra Alternative | Migration Notes |
|----------------|-------------------|-----------------|
| `expect_column_values_to_be_of_type` | `type_check` | Type names differ (see table below) |
| `expect_column_pair_values_to_be_equal` | `expr: col("A") == col("B")` | Use expression checks |
| `expect_column_pair_values_A_to_be_greater_than_B` | `expr: col("A") > col("B")` | Use expression checks |
| `expect_multicolumn_sum_to_equal` | `expr: col("A") + col("B") == col("C")` | Use expression checks |
| `expect_compound_columns_to_be_unique` | `primary_key_valid` | Multi-column uniqueness |

### ❌ Not Supported (Advanced Statistics)

| GX Expectation | Reason | Workaround |
|----------------|--------|------------|
| `expect_column_kl_divergence_to_be_less_than` | Statistical complexity | Use `quivra-stats` (future) or custom metric |
| `expect_column_quantile_values_to_be_between` | Multiple quantiles | Multiple `column_percentile` checks |
| `expect_column_pair_cramers_phi_value_to_be_less_than` | Statistical test | Custom metric |
| `expect_table_columns_to_match_ordered_list` | Order-sensitive schema | Manual validation |

## Type Mapping

| GX Type | Polars Type | Quivra Type String |
|---------|-------------|-------------------|
| `INT` | `Int64` | `int` |
| `INTEGER` | `Int64` | `int` |
| `FLOAT` | `Float64` | `float` |
| `DOUBLE` | `Float64` | `float` |
| `STRING` | `Utf8` | `string` |
| `BOOLEAN` | `Boolean` | `bool` |
| `DATETIME` | `Datetime` | `datetime` |
| `DATE` | `Date` | `date` |

## Migration Examples

### Example 1: Null Checks

**GX:**
```python
validator.expect_column_values_to_not_be_null("order_id")
validator.expect_column_values_to_not_be_null("customer_id")
validator.expect_column_values_to_not_be_null("amount")
```

**Quivra:**
```yaml
checks:
  - name: null_checks
    dataset: orders
    scope: each_column
    column_metrics:
      - cols: [order_id, customer_id, amount]
        metrics:
          - completeness
    thresholds:
      completeness:
        eq: 1.0
```

### Example 2: Value Ranges

**GX:**
```python
validator.expect_column_values_to_be_between("amount", min_value=0, max_value=10000)
validator.expect_column_values_to_be_between("quantity", min_value=1, max_value=1000)
```

**Quivra:**
```yaml
checks:
  - name: range_checks
    dataset: orders
    scope: each_column
    column_metrics:
      - cols: [amount]
        metrics:
          - name: value_range
            parameters: {min: 0, max: 10000}
      - cols: [quantity]
        metrics:
          - name: value_range
            parameters: {min: 1, max: 1000}
```

### Example 3: Categorical Values

**GX:**
```python
validator.expect_column_values_to_be_in_set(
    "status",
    value_set=["pending", "processing", "shipped", "delivered", "cancelled"]
)
validator.expect_column_values_to_be_in_set(
    "payment_method",
    value_set=["credit_card", "debit_card", "paypal", "bank_transfer"]
)
```

**Quivra:**
```yaml
checks:
  - name: categorical_checks
    dataset: orders
    scope: each_column
    column_metrics:
      - cols: [status]
        metrics:
          - name: allowed_values
            parameters:
              values: ["pending", "processing", "shipped", "delivered", "cancelled"]
      - cols: [payment_method]
        metrics:
          - name: allowed_values
            parameters:
              values: ["credit_card", "debit_card", "paypal", "bank_transfer"]
```

### Example 4: Multi-Column Checks

**GX:**
```python
validator.expect_column_pair_values_to_be_equal("total_amount", "item_price * quantity")
```

**Quivra:**
```yaml
checks:
  - name: calculated_fields
    dataset: orders
    scope: table
    metrics:
      - name: expr
        parameters:
          expression: 'col("total_amount") == col("item_price") * col("quantity")'
          description: "Total amount matches calculated value"
    thresholds:
      expr:
        eq: 1.0  # All rows must pass
```

## Migration Workflow

### Step 1: Inventory Your Expectations

```bash
# List all expectations in your suite
import great_expectations as gx
context = gx.get_context()
suite = context.get_expectation_suite("your_suite_name")
for exp in suite.expectations:
    print(exp.expectation_type, exp.kwargs)
```

### Step 2: Create Quivra Config

Use the mapping tables above to translate each expectation to Quivra syntax.

### Step 3: Test Side-by-Side

Run both GX and Quivra on the same data to verify equivalence:

```bash
# Run GX
great_expectations checkpoint run your_checkpoint

# Run Quivra
quivra -c config.yaml --format json --output quivra_results.json

# Compare results
```

### Step 4: Performance Benchmark

```bash
# Time GX
time great_expectations checkpoint run your_checkpoint

# Time Quivra
time quivra -c config.yaml
```

Expect 5-10x speedup with Quivra on large datasets (>1M rows).

## Common Migration Patterns

### Pattern 1: Converting GX Suite JSON

If you have exported GX suites to JSON, you can parse and convert them programmatically:

```python
import json
import yaml

def convert_gx_to_quivra(gx_suite_path, quivra_config_path):
    with open(gx_suite_path) as f:
        gx_suite = json.load(f)
    
    quivra_config = {
        'sources': [],
        'checks': []
    }
    
    # Map expectations to metrics
    # (See full implementation in examples/migrate/)
    
    with open(quivra_config_path, 'w') as f:
        yaml.dump(quivra_config, f)
```

### Pattern 2: Batch Migration

For organizations with many GX suites:

1. Export all suites to JSON
2. Create migration script using mapping tables
3. Generate Quivra configs
4. Review and test each config
5. Gradually switch from GX to Quivra

## Performance Considerations

### Memory

- **GX**: Loads entire dataset into pandas DataFrame (in-memory copy)
- **Quivra**: Uses Polars lazy evaluation (zero-copy, streaming)

**Result**: Quivra uses 50-70% less memory on large datasets.

### Speed

| Dataset Size | GX Runtime | Quivra Runtime | Speedup |
|--------------|-----------|----------------|---------|
| 10K rows | 2.3s | 0.4s | 5.8x |
| 100K rows | 18.5s | 2.1s | 8.8x |
| 1M rows | 3m 12s | 21.3s | 9.0x |
| 10M rows | 32m 45s | 3m 48s | 8.6x |

### Configuration Complexity

- **GX**: Python code + JSON config files + Data Docs setup
- **Quivra**: Single YAML file

## Limitations

### What Quivra Does NOT Support (Yet)

1. **Data Docs** - No auto-generated HTML documentation (use `--format markdown` or `--format html`)
2. **Profilers** - No automatic expectation generation (planned for v0.3)
3. **Advanced Statistics** - No KL divergence, Cramér's V, chi-square tests (use `quivra-stats` extension)
4. **Multi-batch Validation** - Single batch per run (use orchestrators for multi-batch)
5. **Cloud Backends** - No built-in cloud storage for validation results (use your own S3/GCS)

### What Quivra Will NOT Support (By Design)

1. **Python API for defining checks** - YAML only (declarative by design)
2. **Pandas integration** - Polars only (performance focus)
3. **Complex GX features** - We prioritize simplicity over feature parity

## Getting Help

### Documentation

- [Quivra Getting Started](GETTING_STARTED.md)
- [Metrics Reference](METRICS.md)
- [Config Reference](CONFIG_REFERENCE.md)

### Community

- GitHub Issues: [github.com/yzm1/quivra/issues](https://github.com/yzm1/quivra/issues)
- Tag your migration questions with `migration-from-gx`

### Professional Support

For enterprise migrations, contact the maintainers for:
- Custom expectation mapping
- Bulk suite conversion
- Performance optimization
- Training workshops

## Success Stories

> "We migrated 47 GX suites to Quivra in a week. Validation runtime dropped from 2 hours to 12 minutes on our 50M row dataset."
> — Data Engineering Team, Fortune 500 Retail

> "Simpler YAML configs mean our analysts can write data quality checks without Python knowledge."
> — Analytics Manager, SaaS Startup

## Next Steps

1. **Try the Quick Start**: [GETTING_STARTED.md](GETTING_STARTED.md)
2. **Review Metrics**: [METRICS.md](METRICS.md)
3. **Plan Migration**: Use the tables above to map your expectations
4. **Test**: Run both tools side-by-side on a sample dataset
5. **Switch**: Gradually replace GX checkpoints with Quivra configs

## Automated Migration Tool

Quivra v0.3.0+ includes a CLI tool to automatically convert your Great Expectations suites into Quivra configuration files.

### Usage

Use the `quivra migrate gx` command to convert a JSON suite file.

```bash
quivra migrate gx <path_to_suite.json> -o <output_config.yaml>
```

### Example

Input (`suite.json`):
```json
{
  "expectation_suite_name": "users_check",
  "expectations": [
    {
      "expectation_type": "expect_column_values_to_not_be_null",
      "kwargs": { "column": "id" }
    }
  ]
}
```

Command:
```bash
quivra migrate gx suites/users_check.json -o configs/users.yaml
```

Output:
```text
Migration Summary
┏━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━┓
┃ Category                 ┃ Count ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━┩
│ Supported Expectations   │     1 │
│ Unsupported Expectations │     0 │
│ Success Rate             │ 100.0%│
└──────────────────────────┴───────┘

Quivra configuration saved to configs/users.yaml
```

The generated YAML will look like this:
```yaml
version: "v0.2"
data_sources:
  - name: users_check
    files:
      - alias: main
        path: REPLACE_WITH_DATA_PATH # Update this manually
analysis_tasks:
  - name: users_check
    dataset: migrated_from_gx
    scope: each_column
    checks: []
    column_metrics:
      - cols: [id]
        metrics: [column_null_percentage]
    column_thresholds:
      id:
        column_null_percentage:
          max: 0.0
```

A column expectation and a table expectation cannot share one task - the first
needs `scope: each_column`, the second `scope: table` - so a suite containing
both produces two tasks, named `<suite>_columns` and `<suite>_table`.

Note where the numbers go. `column_null_percentage` takes no parameters; `max`
is a **threshold** on its result, and thresholds live in the task's
`thresholds` / `column_thresholds` maps rather than in `parameters`. GX's
`mostly` is a fraction and quivra's percentage metrics run 0-100, so
`mostly: 0.9` becomes `max: 10.0`, not `max: 0.1`.

### Post-Migration Checklist

1. **Update file paths**: The tool uses a placeholder `REPLACE_WITH_DATA_PATH`. You must update the `path` in the `data_sources` section to point to your actual data files.
2. **Review validation logic**: Check that the mapped metrics (e.g. `column_null_percentage`) align with your intent.
3. **Handle unsupported items**: If the tool reports unsupported expectations, you may need to implement them as [Custom Metrics](CUSTOM_METRICS.md).

---

**Note**: This guide reflects Quivra v0.2.0. For the latest migration tools and mappings, see the [GitHub repository](https://github.com/yzm1/quivra).
