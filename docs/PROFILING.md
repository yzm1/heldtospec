# Profile Mode

Quivra's profile mode generates comprehensive statistics and insights about a dataset. This is useful for:

- **Data Exploration**: Quickly understand the structure and content of new data
- **Data Quality Assessment**: Identify potential issues like high null rates or constant columns
- **Schema Documentation**: Generate column-level statistics for documentation
- **Pre-Analysis Checks**: Validate data before running transformations or ML pipelines

## Quick Start

```bash
quivra profile data.csv
```

## Usage

```bash
quivra profile <path> [options]
```

### Arguments

| Argument | Description |
|----------|-------------|
| `path` | Path to the dataset (CSV, JSON, or Parquet) |

### Options

| Option | Description |
|--------|-------------|
| `--minimal` | Skip expensive statistics (faster profiling) |
| `--format {console,json}` | Output format (default: `console`) |

## Profile Statistics

### Table-Level Stats

| Statistic | Description |
|-----------|-------------|
| Row Count | Total number of rows |
| Column Count | Total number of columns |
| Size | Estimated memory size |

### Column-Level Stats

#### All Column Types

| Statistic | Description |
|-----------|-------------|
| Data Type | Polars data type (Int64, String, etc.) |
| Non-null Count | Number of non-null values |
| Null Count | Number of null values |
| Null Percentage | Percentage of null values |
| Distinct Count | Number of unique values |
| Samples | First 5 values |

#### Numeric Columns

| Statistic | Description |
|-----------|-------------|
| Mean | Average value |
| Std | Standard deviation |
| Min/Max | Range of values |
| Median | 50th percentile |
| Q25/Q75 | 25th and 75th percentiles |
| Zeros | Count of zero values |
| Negatives | Count of negative values |

#### String Columns

| Statistic | Description |
|-----------|-------------|
| Min/Max/Avg Length | String length statistics |
| Distinct Count | Number of unique strings |
| Top Values | Most frequent values with counts |
| Detected Patterns | Semantic types (email, URL, UUID, etc.) |

#### Temporal Columns

| Statistic | Description |
|-----------|-------------|
| Min/Max | Date/time range |

#### Boolean Columns

| Statistic | Description |
|-----------|-------------|
| True Count | Number of true values |
| False Count | Number of false values |

## Insights & Warnings

The profiler automatically generates warnings for common data quality issues:

| Warning | Trigger |
|---------|---------|
| High null percentage | > 50% null values |
| Moderate null percentage | > 5% null values |
| Column is completely empty | 100% null values |
| Constant column | Only 1 distinct value |
| Unique column (candidate key) | All values are unique |
| Highly skewed distribution | Large mean/median difference |
| High zero percentage | > 50% zero values |

## Pattern Detection

String columns are analyzed for common patterns:

| Pattern | Examples |
|---------|----------|
| Email | `user@example.com` |
| URL | `https://example.com` |
| UUID | `550e8400-e29b-41d4-a716-446655440000` |
| IPv4 | `192.168.1.1` |
| Phone | `+1-555-123-4567` |

## Examples

### Basic Profile

```bash
quivra profile customers.csv
```

Output:
```
╭─────────────────────────────────────────────────────────────╮
│ Table Profile: customers.csv                                │
╰─────────────────────────────────────────────────────────────╯
Rows:                                                   10,000
Columns:                                                     8
Size:                                                  1.23 MB

──────── Column: id (Int64) ────────
Non-null:                                       10,000 (100.00%)
Null:                                                0 (0.00%)
 Mean    5000.50
 Std     2886.75
 Min        1.00
 Max    10000.00
 Zeros         0
Warnings:
  ⚠️  Unique column (candidate key)

──────── Column: email (String) ────────
Non-null:                                        9,850 (98.50%)
Null:                                              150 (1.50%)
 Distinct      9850
 Avg Len      22.50
Top Values:
  john@example.com: 1
  jane@example.com: 1
  ...
Detected Patterns:
  📧 Email pattern detected
```

### Minimal Profile

For large datasets, use `--minimal` to skip expensive computations:

```bash
quivra profile large_dataset.parquet --minimal
```

This skips:
- Type-specific statistics (mean, std, etc.)
- Pattern detection
- Insights generation

### JSON Output

For programmatic use:

```bash
quivra profile data.json --format json
```

Output:
```json
{
  "name": "data.json",
  "row_count": 1000,
  "column_count": 5,
  "size_bytes": 52000,
  "columns": {
    "id": {
      "name": "id",
      "dtype": "Int64",
      "total_count": 1000,
      "null_count": 0,
      "null_pct": 0.0,
      "distinct_count": 1000,
      "numeric_stats": {
        "min": 1.0,
        "max": 1000.0,
        "mean": 500.5,
        "std": 288.67
      },
      "warnings": ["Unique column (candidate key)"]
    }
  },
  "warnings": []
}
```

## Use Cases

### Data Exploration

```bash
# Quickly understand a new dataset
quivra profile unknown_data.csv

# Check for data quality issues
quivra profile raw_data.parquet | grep "⚠️"
```

### CI/CD Integration

```yaml
# .github/workflows/data-quality.yml
- name: Profile data
  run: |
    quivra profile output/data.parquet --format json > profile.json
    # Check for high null rates
    python -c "
    import json
    profile = json.load(open('profile.json'))
    for col, stats in profile['columns'].items():
        if stats['null_pct'] > 10:
            print(f'Warning: {col} has {stats[\"null_pct\"]:.1f}% nulls')
    "
```

### Pre-ML Pipeline Check

```python
import subprocess
import json

# Profile training data
result = subprocess.run(
    ["quivra", "profile", "train.parquet", "--format", "json"],
    capture_output=True, text=True
)
profile = json.loads(result.stdout)

# Check for issues
for col, stats in profile["columns"].items():
    if "Constant column" in stats.get("warnings", []):
        print(f"⚠️  {col} is constant - consider dropping")
    if stats["null_pct"] > 50:
        print(f"⚠️  {col} has too many nulls - needs imputation")
```

## Supported Formats

| Format | Extensions |
|--------|------------|
| CSV | `.csv` |
| JSON | `.json` |
| Parquet | `.parquet` |

## Performance Considerations

| Dataset Size | Recommendation |
|--------------|----------------|
| < 100K rows | Full profile |
| 100K - 1M rows | Full profile (few seconds) |
| 1M - 10M rows | Consider `--minimal` |
| > 10M rows | Use `--minimal` or sample first |

The `--minimal` flag significantly reduces profiling time by skipping:
- Type-specific analyzers
- Pattern detection
- Insights generation

## Related Commands

- [`quivra diff`](DIFF.md) - Compare two datasets
- [`quivra run`](../README.md) - Run full data quality checks
