# Quivra Configuration DSL v2 Reference (Draft)

> ⚠️ **Status: Draft/Experimental**
> 
> This document describes a future configuration format that is **not yet fully implemented**.
> For the current configuration format, see [CONFIG_REFERENCE.md](CONFIG_REFERENCE.md).
>
> The current implementation uses `sources` / `validate` / `checks` terminology which is
> documented in the main CONFIG_REFERENCE.md.

Quivra v2 introduces a unified, expressive configuration language designed to handle complex data quality workflows, including cross-table checks, anomaly detection, and data contracts.

## Structure

A Quivra v2 configuration file consists of four main sections:

1.  **`version`**: Must be `"2"`.
2.  **`datasets`**: Defines your data sources.
3.  **`checks`**: Defines validation rules.
4.  **`output`**: Defines where results go.

```yaml
version: "2"

datasets:
  ...

checks:
  ...

output:
  ...
```

---

## Datasets

Define your data sources here. Each dataset has a unique name.

### File Source

```yaml
datasets:
  orders:
    source: data/orders.parquet
    # Optional: Filter rows before processing
    filter: pl.col("status") != "deleted"
```

### Multiple Files (Union)

```yaml
datasets:
  logs:
    source:
      - data/logs_2023.parquet
      - data/logs_2024.parquet
```

### Joined Dataset

```yaml
datasets:
  orders_with_customers:
    join:
      left: orders
      right: customers
      on: customer_id
      how: left  # inner, left, right, outer, cross, semi, anti
```

---

## Checks

Checks define what you want to validate. Each check applies to a specific dataset and scope.

### Basic Table Check

```yaml
checks:
  row_count_check:
    dataset: orders
    metric: row_count
    expect:
      min: 1000
```

### Column Checks

Apply metrics to specific columns.

```yaml
checks:
  column_quality:
    dataset: orders
    scope: each_column
    by_column:
      order_id:
        metrics: [completeness, uniqueness]
        expect:
          completeness: { min: 0.99 }
          uniqueness: { eq: 1.0 }
      
      amount:
        metrics:
          - name: value_range
            params: { min: 0 }
```

### Expression Checks

Use Polars expressions for custom logic.

```yaml
checks:
  positive_amount:
    dataset: orders
    expr: pl.col("amount") > 0
```

### Cross-Table References

Validate foreign keys.

```yaml
checks:
  valid_customer:
    dataset: orders
    references:
      column: customer_id
      parent: customers.id
    expect:
      coverage: { eq: 1.0 }
```

### Anomaly Detection

Enable automated anomaly detection based on history.

```yaml
checks:
  volume_anomaly:
    dataset: orders
    metric: row_count
    anomaly:
      enabled: true
      sensitivity: medium
```

---

## Output

Define where the validation results should be sent.

```yaml
output:
  - type: console
  - type: json
    path: results.json
  - type: markdown
    path: report.md
```

## Migration from v1

To migrate an existing v1 configuration file, use the CLI command:

```bash
quivra migrate config old_config.yaml
```

This will convert your configuration to the v2 format in place (or use `--output` to save to a new file).
