# Configuration basics

A HeldToSpec configuration connects data to checks and turns selected metric
values into a pass/fail decision. Start with this page when writing a
configuration; use the [complete reference](CONFIG_REFERENCE.md) when you need
every field and compatibility rule.

## The smallest useful configuration

```yaml
sources:
  - name: orders
    files:
      - alias: data
        path: examples/data/orders.csv

validate:
  - name: required_order_values
    dataset: orders
    scope: each_column
    column_metrics:
      - cols: [order_id, user_id, amount]
        metrics: [column_null_percentage]
    thresholds:
      column_null_percentage:
        max: 0.0
```

Run it from the repository root:

```bash
heldtospec -c config.yaml
```

The configuration has two required ideas:

- `sources` names the data HeldToSpec can load.
- `validate` lists the tasks to run against those sources.

The task above measures null percentages in three columns. If any value exceeds
`0.0`, the gate reports a violation and exits with code `3`.

## Sources and datasets

Each source needs a unique `name`. A task refers to that name through
`dataset`. The entries under `files` can describe local files, remote objects,
or database queries, and multiple entries can be joined into one dataset.

```yaml
sources:
  - name: orders_with_customers
    files:
      - alias: orders
        path: data/orders.parquet
      - alias: customers
        path: data/customers.csv
    join:
      - left: orders.customer_id
        right: customers.id
        how: left
```

Relative paths resolve from the process working directory. Run from a stable
directory in CI and orchestration, or use an absolute path supplied through
the environment.

## Scopes select what a metric sees

The `scope` determines how HeldToSpec slices a dataset before running metrics.
Common choices include:

| Scope | Use it for |
|---|---|
| `table` | Metrics that inspect the complete table |
| `each_column` | The same compatible metric on selected columns |
| `per_group` | Independent checks for each business group |
| `each_row` | Row-oriented checks |
| `sampled` | A deterministic subset of rows |

See the [scope reference](CONFIG_REFERENCE.md#scopes) for required options and
the complete set.

## Checks measure; thresholds decide

`checks` and `column_metrics` select measurements. A threshold converts a
measurement into a decision:

```yaml
validate:
  - name: order_volume
    dataset: orders
    scope: table
    checks: [row_count]
    thresholds:
      row_count:
        min: 1
```

Bounds are inclusive: a value equal to `min`, `max`, or `eq` passes. Confirm a
metric's unit before setting a threshold; percentage metrics use the scales
documented in the [metrics library](METRICS.md).

## Validate before reading data

Check configuration structure and name resolution without running metrics:

```bash
heldtospec -c config.yaml --validate-config
```

Inspect the execution plan, including checks that require source schemas:

```bash
heldtospec -c config.yaml --plan
```

`--validate-config` deliberately does not read data files. `--plan` may inspect
source schemas and can therefore identify additional column and source issues.

## Choose outputs deliberately

The console table is the default human-readable result. Use `--format` for a
one-run export or configure `outputs` for reusable destinations and the
versioned result envelope.

```yaml
outputs:
  - type: json
    path: artifacts/heldtospec-result.json
    required: true
```

See [Result formats and compatibility](RESULT_FORMATS.md) before treating a
format as an automation contract.

## Editor support

The checked-in [JSON Schema](schemas/heldtospec-config-schema.json) provides validation,
completion, and field descriptions in editors that support YAML schemas. The
repository maps it to example and HeldToSpec configuration filenames for the
VS Code YAML extension.

## Next steps

- Browse [runnable examples](examples.md).
- Select checks from the [metrics library](METRICS.md).
- Read the [complete configuration reference](CONFIG_REFERENCE.md).
- Add project-specific logic with [custom metrics](CUSTOM_METRICS.md).
