# Migrating from Great Expectations

HeldToSpec can convert a Great Expectations (GX) expectation-suite JSON file into
a valid HeldToSpec YAML configuration. The converter reports unsupported
expectations instead of silently treating them as migrated.

## Convert a suite

Preview the generated configuration without writing a file:

```bash
heldtospec migrate gx suite.json --preview
```

Write the result to disk:

```bash
heldtospec migrate gx suite.json -o config.yaml
```

The command prints the supported and unsupported expectation counts. It exits
with a configuration error for an unreadable suite or when `--output` is
omitted outside preview mode.

## Supported automatic mappings

The current converter maps these GX expectation types:

| Great Expectations | HeldToSpec metric |
|--------------------|---------------|
| `expect_column_values_to_not_be_null` | `column_null_percentage` |
| `expect_column_values_to_be_null` | `column_null_percentage` |
| `expect_column_values_to_be_unique` | `column_uniqueness_percentage` |
| `expect_column_values_to_match_regex` | `regex_match` |
| `expect_column_values_to_not_match_regex` | `regex_match` |
| `expect_column_values_to_be_in_set` | `enum_check` |
| `expect_column_values_to_be_between` | `range_check` |
| `expect_table_row_count_to_be_between` | `row_count` |
| `expect_table_row_count_to_equal` | `row_count` |
| `expect_column_mean_to_be_between` | `column_mean` |
| `expect_column_median_to_be_between` | `column_median` |
| `expect_column_min_to_be_between` | `column_min` |
| `expect_column_max_to_be_between` | `column_max` |
| `expect_column_sum_to_be_between` | `column_sum` |

Other expectation types are listed as unsupported and omitted from the
generated checks. Add an equivalent built-in or [custom metric](CUSTOM_METRICS.md)
after reviewing the generated file.

## Generated configuration

Given this suite:

```json
{
  "expectation_suite_name": "users_check",
  "expectations": [
    {
      "expectation_type": "expect_column_values_to_not_be_null",
      "kwargs": {"column": "id"}
    },
    {
      "expectation_type": "expect_table_row_count_to_be_between",
      "kwargs": {"min_value": 1, "max_value": 100000}
    }
  ]
}
```

the converter creates separate table and column tasks because those metrics
require different scopes:

```yaml
version: v0.2
data_sources:
  - name: migrated_from_gx
    files:
      - alias: main
        path: REPLACE_WITH_DATA_PATH
analysis_tasks:
  - name: users_check_table
    dataset: migrated_from_gx
    scope: table
    checks: [row_count]
    thresholds:
      row_count:
        min: 1
        max: 100000
  - name: users_check_columns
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

Replace `REPLACE_WITH_DATA_PATH` before running the config:

```bash
heldtospec -c config.yaml --validate-config
heldtospec -c config.yaml
```

## Threshold conversion

GX's `mostly` value is a fraction, while HeldToSpec's percentage metrics return a
number from 0 to 100. The converter performs the required scaling and direction
change. For example:

- `expect_column_values_to_not_be_null(..., mostly=0.9)` becomes
  `column_null_percentage` with `max: 10.0`.
- `expect_column_values_to_be_unique(..., mostly=0.95)` becomes
  `column_uniqueness_percentage` with `min: 95.0`.
- `expect_column_values_to_be_in_set(..., mostly=0.8)` becomes `enum_check`
  with `min: 80.0` and the GX value set passed as `allowed`.

Metric parameters and pass/fail thresholds remain separate. Bounds passed to
`range_check` live under `parameters`, while the required compliance percentage
lives under the task's threshold map.

## Manual conversion example

A hand-written equivalent of common GX checks looks like this:

```yaml
sources:
  - name: orders
    files:
      - alias: orders
        path: data/orders.parquet

validate:
  - name: order_columns
    dataset: orders
    scope: each_column
    column_metrics:
      - cols: [order_id]
        metrics: [column_null_percentage, column_uniqueness_percentage]
      - cols: [amount]
        metrics:
          - name: range_check
            parameters:
              min: 0
              max: 10000
    column_thresholds:
      order_id:
        column_null_percentage: {max: 0.0}
        column_uniqueness_percentage: {min: 100.0}
      amount:
        range_check: {min: 100.0}
```

## Post-migration checklist

1. Replace the placeholder data path.
2. Review the unsupported-expectation list printed by the converter.
3. Confirm `mostly`-derived thresholds match your intended tolerance.
4. Run `heldtospec -c config.yaml --validate-config` for schema and registry checks.
5. Run the migrated config against representative data and compare the results
   with the original GX suite before switching production workflows.

See the [configuration reference](CONFIG_REFERENCE.md) and
[metrics reference](METRICS.md) for available manual mappings.
