# Plan: Profile Mode

## Overview

Generate comprehensive data profiles—fast, Polars-powered alternative to pandas-profiling/ydata-profiling.

Profiling answers: "What does this data look like?" before writing any validation config.

## Goals

1. Fast profiling using Polars (10x+ faster than pandas-profiling)
2. Rich statistics per column type
3. Multiple output formats (console, JSON, HTML)
4. Integration with inference and contract generation

## Non-Goals

- Correlations between all column pairs (too expensive for wide data)
- ML-based insights
- Interactive exploration (use data tools for that)

## CLI Interface

```bash
# Basic profile
quivra profile data.parquet
quivra profile data.csv

# Output formats
quivra profile data.parquet --format json --output profile.json
quivra profile data.parquet --format html --output profile.html

# Profile specific columns
quivra profile data.parquet --columns id,name,amount

# Minimal profile (fast)
quivra profile data.parquet --minimal

# With sample data
quivra profile data.parquet --include-samples 5

# Profile multiple files
quivra profile data/*.parquet --output profiles/
```

## Profile Contents

### Table-Level Stats
```
Table Profile: orders.parquet
═══════════════════════════════════════
Rows:           1,234,567
Columns:        12
Size:           156.7 MB
Duplicate Rows: 0 (0.00%)
Completely Empty Rows: 0
```

### Column Profiles

#### Numeric Columns
```
Column: order_amount (Float64)
───────────────────────────────────────
Non-null:       1,230,000 (99.63%)
Null:           4,567 (0.37%)
Unique values:  12,345

Statistics:
  Mean:         47.82
  Std:          23.45
  Min:          0.01
  25%:          28.50
  Median:       42.00
  75%:          62.30
  Max:          999.99
  
Distribution: [histogram visualization]
  0-50:    ████████████████ 65%
  50-100:  ████████ 30%
  100+:    ██ 5%
  
Zeros: 123 (0.01%)
Negative: 0 (0.00%)
```

#### String Columns
```
Column: status (String)
───────────────────────────────────────
Non-null:       1,234,567 (100.00%)
Null:           0 (0.00%)
Unique values:  4

Value Distribution:
  shipped:      ████████████████ 45.2%
  delivered:    ████████████ 32.1%
  pending:      ██████ 18.5%
  cancelled:    ██ 4.2%

Length Statistics:
  Min length:   7 (pending)
  Max length:   9 (cancelled, delivered)
  Mean length:  8.1

Pattern Detection:
  All lowercase: true
  Contains digits: false
  Likely enum: true (4 unique values)
```

#### DateTime Columns
```
Column: created_at (DateTime)
───────────────────────────────────────
Non-null:       1,234,567 (100.00%)
Null:           0 (0.00%)

Range:
  Earliest:     2023-01-01 00:00:00
  Latest:       2026-01-04 23:59:59
  Span:         3 years, 3 days
  
Distribution by Year:
  2023:         ████████ 30%
  2024:         ████████████ 45%
  2025:         ██████ 23%
  2026:         ▏ 2%
  
Gaps:           None detected (daily resolution)
Future dates:   0
```

#### Boolean Columns
```
Column: is_active (Boolean)
───────────────────────────────────────
Non-null:       1,234,567 (100.00%)
True:           1,000,000 (81.0%)
False:          234,567 (19.0%)
```

### Warnings/Insights
```
⚠️ Warnings:
  - customer_id has 0.5% nulls (expected FK to be non-null?)
  - order_amount has outliers: 45 values > 3 std from mean
  - email appears to contain PII (89% match email pattern)
  - created_at has 3 gaps > 24h in time series
  
💡 Suggestions:
  - status looks like an enum (4 values) - consider allowed_values check
  - order_id is 100% unique - likely primary key
  - phone_number matches pattern ^\d{3}-\d{3}-\d{4}$ - consider regex check
```

## JSON Output Schema

```json
{
  "table": {
    "file": "orders.parquet",
    "rows": 1234567,
    "columns": 12,
    "size_bytes": 156700000,
    "duplicate_rows": 0
  },
  "columns": {
    "order_id": {
      "type": "Int64",
      "nullable": false,
      "null_count": 0,
      "null_percentage": 0.0,
      "unique_count": 1234567,
      "unique_percentage": 100.0,
      "stats": {
        "min": 1,
        "max": 1234567,
        "mean": 617284.0
      }
    },
    "order_amount": {
      "type": "Float64",
      "nullable": true,
      "null_count": 4567,
      "stats": {
        "mean": 47.82,
        "std": 23.45,
        "min": 0.01,
        "max": 999.99,
        "percentiles": {
          "25": 28.50,
          "50": 42.00,
          "75": 62.30,
          "95": 89.50,
          "99": 156.00
        }
      },
      "histogram": [
        {"bin": "0-50", "count": 801970, "percentage": 0.65},
        {"bin": "50-100", "count": 370370, "percentage": 0.30}
      ]
    }
  },
  "warnings": [
    {
      "column": "customer_id",
      "type": "unexpected_nulls",
      "message": "0.5% null values in likely FK column"
    }
  ],
  "suggestions": [
    {
      "column": "status",
      "type": "enum_candidate",
      "values": ["shipped", "delivered", "pending", "cancelled"]
    }
  ]
}
```

## Architecture

```
src/quivra/profile/
├── __init__.py
├── models.py          # TableProfile, ColumnProfile
├── analyzers/
│   ├── numeric.py     # Numeric column stats
│   ├── string.py      # String column stats
│   ├── temporal.py    # DateTime column stats
│   ├── boolean.py     # Boolean column stats
│   └── patterns.py    # Pattern detection (email, phone, etc.)
├── insights.py        # Warning and suggestion generation
├── renderers/
│   ├── console.py     # Terminal output
│   ├── json.py        # JSON output
│   └── html.py        # HTML report
└── cli.py             # CLI commands
```

## Performance

Target: Profile 10M rows in < 30 seconds

Strategies:
- Single-pass statistics where possible
- Lazy evaluation until output needed
- Sampling for expensive operations (pattern detection)
- Parallel column analysis

```python
# Parallel column profiling
profiles = {}
with ThreadPoolExecutor() as executor:
    futures = {
        executor.submit(profile_column, df.select(col)): col
        for col in df.columns
    }
    for future in as_completed(futures):
        col = futures[future]
        profiles[col] = future.result()
```

## Integration with Other Features

### Schema Inference
```bash
# Profile → Infer → Generate config
quivra profile data.parquet --output profile.json
quivra infer --from-profile profile.json --output config.yaml
```

### Contract Generation
```bash
# Profile → Contract
quivra profile data.parquet | quivra contract init --from-stdin
```

## Implementation Phases

### Phase 1: Basic Profiling (Must)
- Table-level stats (rows, columns, size)
- Numeric column stats (count, null, min, max, mean, std)
- String column stats (count, null, unique, lengths)
- Console output

### Phase 2: Enhanced Stats (Should)
- Percentiles for numeric
- Histograms
- Value frequency for low-cardinality strings
- DateTime range and distribution

### Phase 3: Pattern Detection (Should)
- Email pattern detection
- URL pattern detection
- Phone number patterns
- PII warnings

### Phase 4: JSON Output (Should)
- Structured JSON format
- Machine-readable for downstream tools

### Phase 5: Insights (Should)
- Enum detection
- Primary key detection
- Foreign key hints
- Outlier warnings

### Phase 6: HTML Report (Could)
- Interactive visualizations
- Expandable column details
- Export as standalone file

### Phase 7: Performance (Could)
- Parallel column analysis
- Sampling for large files
- Streaming for very large files

## Success Metrics

- 10M rows profiled in < 30s
- All major column types covered
- Profile → Infer generates valid config

## Open Questions

1. How many percentiles to compute?
   - **Decision**: 5, 25, 50, 75, 95, 99 by default

2. Histogram bin count?
   - **Decision**: 10 bins for console, configurable for JSON/HTML

3. Pattern detection accuracy requirement?
   - **Decision**: High precision (low false positives), accept lower recall

## References

- [ydata-profiling](https://github.com/ydataai/ydata-profiling) - pandas-profiling successor
- [sweetviz](https://github.com/fbdesignpro/sweetviz) - Visual EDA
- [Polars describe()](https://pola.rs/docs/python/stable/reference/dataframe/api/polars.DataFrame.describe.html)
