# Diff Mode

Quivra's diff mode compares two datasets and reports on schema and statistical differences. This is useful for:

- **Data Migration Validation**: Verify that transformed data matches the source
- **Schema Evolution Tracking**: Detect column additions, removals, or type changes
- **Data Pipeline Monitoring**: Compare outputs across different runs
- **Pre/Post Processing Checks**: Ensure transformations haven't corrupted data

## Quick Start

```bash
quivra diff old_data.csv new_data.csv
```

## Usage

```bash
quivra diff <old> <new> [options]
```

### Arguments

| Argument | Description |
|----------|-------------|
| `old` | Path to the original/baseline dataset (CSV, JSON, or Parquet) |
| `new` | Path to the new/updated dataset (CSV, JSON, or Parquet) |

### Options

| Option | Description |
|--------|-------------|
| `--schema-only` | Only compare schemas (faster, skips statistical comparison) |
| `--format {console,json}` | Output format (default: `console`) |

## Comparison Types

### Schema Comparison

Detects structural changes between datasets:

- **Added Columns**: Columns present in `new` but not in `old`
- **Removed Columns**: Columns present in `old` but not in `new`
- **Type Changes**: Columns with different data types

### Statistical Comparison

Compares aggregate statistics for each column:

| Metric | Description |
|--------|-------------|
| Row Count | Total number of rows in each dataset |
| Null Count | Number of null values per column |
| Mean | Average value for numeric columns |
| Min/Max | Range for numeric columns |
| Distinct Count | Number of unique values |

## Examples

### Basic Comparison

```bash
quivra diff data/v1.csv data/v2.csv
```

Output:
```
╭────────────────────────────────────────────────────────────╮
│ Dataset Diff: v1.csv vs v2.csv                             │
╰────────────────────────────────────────────────────────────╯

Schema Changes:
  + new_column (added, type: String)
  - old_column (removed)
  ~ status: String → Int64

Statistics Changes:
  Row Count: 1000 → 1200 (+200)
  
  Column: price
    Mean: 29.99 → 34.50 (+15.0%)
    Nulls: 5 → 12 (+7)
```

### Schema-Only Comparison

For large datasets, use `--schema-only` for faster comparison:

```bash
quivra diff large_old.parquet large_new.parquet --schema-only
```

### JSON Output

For programmatic use or CI/CD integration:

```bash
quivra diff old.json new.json --format json
```

Output:
```json
{
  "dataset_name": "old.json vs new.json",
  "schema_diff": {
    "added_columns": ["new_col"],
    "removed_columns": [],
    "type_changes": {}
  },
  "stats_diff": {
    "old_row_count": 1000,
    "new_row_count": 1200,
    "columns": {
      "price": {
        "old_mean": 29.99,
        "new_mean": 34.50
      }
    }
  }
}
```

## Supported Formats

| Format | Extensions |
|--------|------------|
| CSV | `.csv` |
| JSON | `.json` |
| Parquet | `.parquet` |

Both datasets can be in different formats:

```bash
quivra diff source.csv transformed.parquet
```

## Use Cases

### CI/CD Pipeline Integration

```yaml
# .github/workflows/data-validation.yml
- name: Compare data snapshots
  run: |
    quivra diff snapshots/baseline.parquet output/current.parquet --format json > diff.json
    if grep -q '"type_changes": {' diff.json && ! grep -q '"type_changes": {}' diff.json; then
      echo "Schema changed!"
      exit 1
    fi
```

### Data Migration Validation

```bash
# Compare source and migrated data
quivra diff legacy_system.csv new_system.csv

# Check only schema compatibility
quivra diff legacy_system.csv new_system.csv --schema-only
```

### Before/After Transformation

```python
# Python script
import subprocess

# Run transformation
# ... your ETL logic ...

# Validate results
result = subprocess.run(
    ["quivra", "diff", "input.csv", "output.csv", "--format", "json"],
    capture_output=True, text=True
)
print(result.stdout)
```

## Interpreting Results

### Schema Diff

| Symbol | Meaning |
|--------|---------|
| `+` | Column added in new dataset |
| `-` | Column removed from old dataset |
| `~` | Column type changed |

### Stats Diff

- **Positive percentages**: Metric increased
- **Negative percentages**: Metric decreased
- **Null changes**: Watch for unexpected null increases

## Limitations

- Row-level diff (matching by key) is not yet implemented (see `--key` option, coming soon)
- Large datasets with many columns may produce verbose output
- Nested JSON structures are flattened for comparison

## Related Commands

- [`quivra profile`](PROFILING.md) - Generate detailed statistics for a single dataset
- [`quivra run`](../README.md) - Run full data quality checks
