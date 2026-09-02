# Dataset Diff

`heldtospec diff` compares two local tabular datasets. It reports schema changes,
row-count changes, and changed aggregate statistics for columns shared by both
inputs.

```bash
heldtospec diff old.parquet new.parquet
```

## Options

| Option | Effect |
|---|---|
| `--schema-only` | Compare column names and types without collecting statistics. |
| `--format console` | Render Rich terminal tables (default). |
| `--format json` | Emit the complete result as JSON. |
| `--exit-code` | Exit 1 when any schema, row-count, or recorded statistic differs. |

Without `--exit-code`, a successfully completed comparison exits zero even
when it finds differences. Use the flag for a CI gate:

```bash
heldtospec diff snapshots/orders.parquet output/orders.parquet --exit-code
```

## What is compared

The schema comparison reports:

- columns added to the new dataset;
- columns removed from the new dataset; and
- changed Polars data types for common columns.

The statistics comparison always checks row count. For each common column it
compares null count; numeric columns also compare minimum, maximum, mean, and
standard deviation. Only changed column statistics appear in the result.

This is an aggregate comparison. It does not join rows by a key or report
individual inserted, deleted, or modified records.

## JSON result

```bash
heldtospec diff old.csv new.csv --format json
```

The top-level shape is:

```json
{
  "dataset_name": "old.csv vs new.csv",
  "schema_diff": {
    "added_columns": [],
    "removed_columns": [],
    "type_changes": []
  },
  "stats_diff": {
    "old_row_count": 100,
    "new_row_count": 105,
    "row_count_diff": 5,
    "row_count_pct": 5.0,
    "column_diffs": {
      "amount": {
        "column": "amount",
        "stats": [
          {
            "metric": "mean",
            "old_value": 10.0,
            "new_value": 12.0,
            "pct_change": 20.0
          }
        ]
      }
    }
  }
}
```

`stats_diff` is `null` with `--schema-only`. Percentage change from a zero
value to a nonzero value is serialized as the string `"Infinity"` (or
`"-Infinity"`), because JSON has no numeric infinity literal.

## Input formats

Diff mode uses HeldToSpec's local file-loader registry rather than maintaining a
separate format list. Run `heldtospec plugins list --loaders` to see the formats
available in the current installation; some formats require their optional
dependency extra.

## See also

- [Profiling](PROFILING.md)
- [CLI Reference](CLI.md#subcommands)
