# Plan: Diff Mode

## Overview

Compare two datasets and report:
- **Schema changes**: Columns added, removed, type changes
- **Data changes**: Row counts, value distributions, actual row differences
- **Quality changes**: Metric differences between datasets

Essential for debugging data issues and validating ETL changes.

## Goals

1. Fast schema comparison
2. Statistical data comparison (distributions, aggregates)
3. Optional row-level diff with key matching
4. Multiple output formats (console, JSON, HTML)

## Non-Goals

- Real-time change data capture
- Version control for data (use DVC, LakeFS)
- Diff of configs (use git)

## CLI Interface

```bash
# Basic diff
quivra diff old.parquet new.parquet

# Schema only (fast)
quivra diff old.parquet new.parquet --schema-only

# With key for row matching
quivra diff old.parquet new.parquet --key order_id

# Compare directories (multi-table)
quivra diff old_data/ new_data/

# Output formats
quivra diff old.parquet new.parquet --format json
quivra diff old.parquet new.parquet --format html --output diff_report.html

# Compare against baseline
quivra diff --baseline data/baseline.parquet --current data/latest.parquet

# Fail if differences exceed threshold
quivra diff old.parquet new.parquet --fail-on-schema-change
quivra diff old.parquet new.parquet --max-row-diff 1%
```

## Diff Types

### Schema Diff

```
Schema Changes:
  + new_column (String)           # Added
  - removed_column (Int64)        # Removed
  ~ type_changed: Int32 → Int64   # Type change
  ~ nullable: false → true        # Constraint change
  
  Columns unchanged: 15
```

### Statistical Diff

```
Data Statistics:
  Row count: 10,000 → 10,523 (+5.23%)
  
  Column: order_amount
    Mean:   45.23 → 47.81 (+5.7%)
    Stddev: 12.34 → 13.01 (+5.4%)
    Nulls:  0.5%  → 1.2%  (+0.7pp)
    Min:    0.01  → 0.01  (unchanged)
    Max:    999   → 1,250 (+25.1%)
  
  Column: status
    Cardinality: 4 → 5 (+1)
    New values: ["refunded"]
    Missing values: []
```

### Row-Level Diff (Optional)

```
Row Differences (by order_id):
  Added rows:      523
  Removed rows:    0
  Modified rows:   47
  Unchanged rows:  9,477
  
  Sample modifications:
    order_id=12345: amount changed 50.00 → 55.00
    order_id=12346: status changed "pending" → "shipped"
```

## Comparison Algorithms

### Schema Comparison
```python
def compare_schemas(old: pl.Schema, new: pl.Schema) -> SchemaDiff:
    added = set(new.names()) - set(old.names())
    removed = set(old.names()) - set(new.names())
    common = set(old.names()) & set(new.names())
    
    type_changes = {}
    for col in common:
        if old[col] != new[col]:
            type_changes[col] = (old[col], new[col])
    
    return SchemaDiff(added, removed, type_changes)
```

### Statistical Comparison
```python
def compare_statistics(old: pl.DataFrame, new: pl.DataFrame) -> StatsDiff:
    for col in common_columns:
        old_stats = old.select(
            pl.col(col).mean().alias("mean"),
            pl.col(col).std().alias("std"),
            pl.col(col).null_count().alias("nulls"),
        ).collect()
        # Compare with new...
```

### Row-Level Comparison
```python
def compare_rows(old: pl.DataFrame, new: pl.DataFrame, key: str) -> RowDiff:
    # Anti-join to find added/removed
    added = new.join(old, on=key, how="anti")
    removed = old.join(new, on=key, how="anti")
    
    # Inner join to find modified
    matched = old.join(new, on=key, suffix="_new")
    # Compare each column...
```

## Output Formats

### Console (Default)
Colored, human-readable diff output.

### JSON
```json
{
  "schema": {
    "added": ["new_col"],
    "removed": ["old_col"],
    "type_changes": {"amount": ["Int32", "Int64"]}
  },
  "statistics": {
    "row_count": {"old": 10000, "new": 10523, "change": 0.0523},
    "columns": {
      "amount": {
        "mean": {"old": 45.23, "new": 47.81, "change": 0.057}
      }
    }
  },
  "rows": {
    "added": 523,
    "removed": 0,
    "modified": 47
  }
}
```

### HTML
Interactive report with:
- Collapsible sections
- Charts for distributions
- Sortable tables of changes

## Architecture

```
src/quivra/diff/
├── __init__.py
├── models.py          # SchemaDiff, StatsDiff, RowDiff
├── schema.py          # Schema comparison
├── stats.py           # Statistical comparison
├── rows.py            # Row-level diff
├── renderers/
│   ├── console.py     # Terminal output
│   ├── json.py        # JSON output
│   └── html.py        # HTML report
└── cli.py             # CLI commands
```

## Performance Considerations

- **Schema-only**: Instant (no data scan)
- **Statistics**: Single pass, O(n)
- **Row-level**: O(n log n) with sort-merge or O(n) with hash join
- **Large files**: Stream processing, don't load all into memory

For billion-row datasets:
```bash
# Sample-based comparison
quivra diff large1.parquet large2.parquet --sample 1%

# Column-wise comparison (skip row diff)
quivra diff large1.parquet large2.parquet --no-row-diff
```

## Implementation Phases

### Phase 1: Schema Diff (Must)
- Compare column names and types
- Detect added/removed columns
- CLI: `quivra diff --schema-only`

### Phase 2: Statistical Diff (Must)
- Row count comparison
- Basic stats per column (mean, std, null%, cardinality)
- Console output

### Phase 3: Output Formats (Should)
- JSON output
- Structured console output
- `--format` flag

### Phase 4: Row-Level Diff (Should)
- Key-based matching
- Added/removed/modified row detection
- Sample modified rows

### Phase 5: Multi-Table (Should)
- Compare directories
- Match files by name pattern
- Summary across tables

### Phase 6: HTML Report (Could)
- Interactive visualization
- Distribution charts
- Exportable report

### Phase 7: Advanced (Could)
- Sampling for large files
- Streaming comparison
- Fail thresholds for CI

## Success Metrics

- Schema diff < 1s for any file size
- Statistical diff < 10s for 10M rows
- Row-level diff < 60s for 1M rows with index

## Open Questions

1. How to handle different column orders?
   - **Decision**: Order doesn't matter, match by name

2. Floating point comparison tolerance?
   - **Decision**: Configurable, default 1e-9 relative tolerance

3. Large file row-level diff?
   - **Decision**: Require explicit flag, warn about memory

## References

- [daff](https://github.com/paulfitz/daff) - CSV diff tool
- [data-diff](https://github.com/datafold/data-diff) - Database diff tool
- [dbt compare](https://github.com/datafold/dbt-compare) - dbt model comparison
