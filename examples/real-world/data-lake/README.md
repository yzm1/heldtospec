# Data Lake Star Schema Validation Example

This example demonstrates data quality validation for a data lake with multiple related tables using Quivra.

## Overview

Modern data lakes often follow star or snowflake schemas with fact and dimension tables. This example showcases validation checks across multiple tables, simulating a typical e-commerce data warehouse with orders (fact), customers, products, and warehouses (dimensions).

## Sample Data

### Tables

| Table | Type | Rows | Description |
|-------|------|------|-------------|
| orders.csv | Fact | 20 | Order transactions |
| customers.csv | Dimension | 13 | Customer master data |
| products.csv | Dimension | 6 | Product catalog |
| warehouses.csv | Dimension | 3 | Warehouse locations |

### Intentional Data Quality Issues

| Issue | Table | Row | Description |
|-------|-------|-----|-------------|
| **Orphan customer** | orders | ORD007 | References CUST999 (doesn't exist) |
| **Orphan product** | orders | ORD011 | References PROD999 (doesn't exist) |
| **Orphan warehouse** | orders | ORD016 | References WH999 (doesn't exist) |

> **Note**: True referential integrity checks (cross-table foreign key validation) require Quivra's cross-table validation features (Phase 13 in roadmap). This example demonstrates per-table validation patterns.

## Validation Checks

### Orders (Fact Table)

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Primary key unique | `column_uniqueness_percentage` | min: 100% | No duplicate orders |
| Critical fields complete | `column_null_percentage` | max: 0% | Required fields present |
| Status valid | `regex_match` | min: 100% | Known status values only |
| Quantity positive | `column_min` | min: 1 | Valid order quantities |
| Discount range | `column_min`/`column_max` | 0-100% | Valid discount percentages |

### Customers (Dimension)

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Primary key unique | `column_uniqueness_percentage` | min: 100% | No duplicate customers |
| Critical fields complete | `column_null_percentage` | max: 0% | Required fields present |
| Segment valid | `regex_match` | min: 100% | BRONZE/SILVER/GOLD/PLATINUM |
| Region valid | `regex_match` | min: 100% | NORTH/SOUTH/EAST/WEST |
| Email format | `email_format` | min: 95% | Valid email addresses |

### Products (Dimension)

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Primary key unique | `column_uniqueness_percentage` | min: 100% | No duplicate products |
| Critical fields complete | `column_null_percentage` | max: 0% | Required fields present |
| Price positive | `column_min` | min: 0.01 | Valid pricing |
| Stock non-negative | `column_min` | min: 0 | Valid inventory |

### Warehouses (Dimension)

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Primary key unique | `column_uniqueness_percentage` | min: 100% | No duplicate warehouses |
| Critical fields complete | `column_null_percentage` | max: 0% | Required fields present |
| Capacity positive | `column_min` | min: 1 | Valid capacity |
| Region valid | `regex_match` | min: 100% | NORTH/SOUTH/EAST/WEST |

## Running the Example

From the repository root:

```bash
# Run validation
quivra -c examples/real-world/data-lake/config.yaml

# Output detailed JSON report
quivra -c examples/real-world/data-lake/config.yaml --format json --out results.json
```

## Expected Results

All validation checks pass. The orphan foreign key references (CUST999, PROD999, WH999) would be detected by cross-table referential integrity checks (future feature).

## Use Cases

This example is applicable for:

- **Data warehouses**: Snowflake, Redshift, BigQuery, Databricks
- **Data lakes**: S3/ADLS/GCS with Parquet/Delta/Iceberg
- **ETL pipelines**: dbt, Airflow, Prefect validation steps
- **Medallion architecture**: Bronze/Silver/Gold layer validation
- **Star/snowflake schemas**: Dimension and fact table quality

## Schema Overview

```
                    ┌─────────────────┐
                    │   warehouses    │
                    │ (Dimension)     │
                    │                 │
                    │ warehouse_id PK │
                    │ warehouse_name  │
                    │ location        │
                    │ region          │
                    └────────┬────────┘
                             │
┌─────────────────┐  ┌───────┴───────┐  ┌─────────────────┐
│   customers     │  │    orders     │  │    products     │
│ (Dimension)     │  │   (Fact)      │  │ (Dimension)     │
│                 │  │               │  │                 │
│ customer_id PK  │◄─┤ customer_id FK│  │ product_id PK   │
│ first_name      │  │ product_id FK ├─►│ product_name    │
│ last_name       │  │ warehouse_id FK│ │ category        │
│ email           │  │ order_id PK   │  │ unit_price      │
│ segment         │  │ quantity      │  │ stock_quantity  │
│ region          │  │ total_amount  │  └─────────────────┘
└─────────────────┘  │ status        │
                     └───────────────┘
```

## Extending This Example

### Cross-Table Validation (Future)
```yaml
# When referential integrity feature is available:
- name: orders_customer_fk
  description: "All orders reference valid customers"
  dataset: orders
  references:
    table: customers
    local_key: customer_id
    foreign_key: customer_id
  metrics:
    - referential_integrity
  thresholds:
    referential_integrity:
      min: 100.0
```

### Additional Checks to Consider

- **Cardinality validation**: Ensure expected 1:N relationships
- **Date consistency**: Order dates after customer creation dates
- **Aggregate reconciliation**: Sum of order totals matches daily summaries
- **Schema evolution**: Track column additions/removals over time
