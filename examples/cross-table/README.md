# Data lake multi-table validation example

This example demonstrates cross-table validation in a typical data lake scenario with dimension and fact tables.

## Scenario

A retail data warehouse with:
- **Dimension Tables**: Customers, Products, Stores
- **Fact Table**: Sales transactions

## Data quality checks

### 1. Dimension table validation
- Row count validation
- Primary key null checks
- Primary key uniqueness checks

### 2. Foreign key validation (cross-table)
- Orphan detection (sales with non-existent customers/products/stores)
- Orphan row sampling for debugging
- Lookup coverage analysis

### 3. Fact table validation
- Amount range checks
- Null rate monitoring

### 4. Join cardinality validation
- Average sales per customer
- Dimension key uniqueness verification

## Files

- `data_lake_example.yaml` - HeldToSpec configuration
- `generate_data.py` - Sample data generator
- `data/` - Generated parquet files (4 tables, 1170 total rows)

## Running the example

1. Generate sample data (already done):
```bash
python examples/cross-table/generate_data.py
```

2. Run validation:
```bash
heldtospec -c examples/cross-table/data_lake_example.yaml
```

## Expected results

The validation will **fail** due to:
- 6 orphan customer IDs in sales (C9999, C9998)
- 3 orphan product IDs in sales (P9999)

This is intentional to demonstrate referential integrity checks.

## Key metrics used

| Metric | Purpose |
|--------|---------|
| `orphan_count` | Count foreign key violations |
| `orphan_rows` | Sample orphaned records for debugging |
| `lookup_coverage` | Measure dimension table usage |
| `cardinality_ratio` | Validate join relationships |
| `join_key_uniqueness` | Ensure dimension keys are unique |

## Learn more

- [Cross-Table Metrics Documentation](../../docs/CONFIG_REFERENCE.md#cross-table-references)
- [Foreign Key Validation Guide](../../docs/FEATURES.md#referential-integrity)
