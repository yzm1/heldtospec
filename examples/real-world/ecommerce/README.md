# E-commerce order data validation example

This example demonstrates how to use HeldToSpec to validate e-commerce order data with real-world data quality requirements.

## Scenario

An e-commerce platform exports daily order data that needs validation before being loaded into a data warehouse. The validation ensures:

1. **Required fields** are always present
2. **Monetary values** are within valid ranges (no negatives, reasonable limits)
3. **Status codes** match the expected enum values
4. **Currency codes** have the ISO 4217 shape (three uppercase letters)
5. **Order IDs** are unique (no duplicates)

## Files

| File | Description |
|------|-------------|
| `orders.csv` | Sample order data with intentional quality issues |
| `config.yaml` | HeldToSpec configuration with validation rules |

## Running the example

```bash
# From the repository root
heldtospec -c examples/real-world/ecommerce/config.yaml
```

## Expected output

The run reports four violations and exits with code `3` (threshold violation).

| Task | Column | Metric | Value | Issue |
|------|--------|--------|-------|-------|
| `required_fields` | `customer_id` | `column_null_percentage` | 5.0 | Missing customer ID (row 11) |
| `required_fields` | `order_date` | `column_null_percentage` | 5.0 | Missing order date (row 13) |
| `valid_status` | `status` | `allowed_values` | 1 | `invalid_status` (row 15) |
| `non_negative_amounts` | `total_amount` | `value_range` | 1 | Negative price (row 14) |

The order ID uniqueness and currency checks pass on this data. The
`overall_quality` task also reports `column_max` of 9999.99 on `total_amount`,
a potential outlier (row 19), without gating on it.

## Expected issues

The sample data intentionally contains quality issues that HeldToSpec should detect:

| Row | Issue | Field | Problem |
|-----|-------|-------|---------|
| 11 | Missing customer_id | `customer_id` | NULL value |
| 13 | Missing order_date | `order_date` | NULL value |
| 14 | Invalid price | `total_amount` | Negative value (-50.00) |
| 15 | Invalid status | `status` | "invalid_status" not in the allowed values |

## Data quality checks

### 1. Overall quality metrics
`overall_quality` reports row count, null percentage and uniqueness percentage
for every column. It adds `column_min`, `column_max` and `column_mean` for
`total_amount`, `discount_amount` and `items_count`, and sets no thresholds.

### 2. Required fields
`required_fields` fails when `order_id`, `customer_id` or `order_date` has any
nulls (`column_null_percentage` with `max: 0.0`).

### 3. Uniqueness check
`order_id_uniqueness` requires `column_uniqueness_percentage` of 100 on `order_id`.

### 4. Status values
`valid_status` counts `status` values outside the allowed list with
`allowed_values` and fails on any.

### 5. Non-negative amounts
`non_negative_amounts` counts values below 0 in `total_amount`,
`discount_amount` and `items_count` with `value_range` and fails on any.

### 6. Currency codes
`currency_code_format` requires every `currency` value to match `^[A-Z]{3}$`.

## Customizing for your data

To adapt this example for your own e-commerce data:

1. **Update file paths** in `config.yaml` to point to your data
2. **Adjust column names** to match your schema
3. **Modify thresholds** based on your business rules, for example an upper
   bound on order value in `non_negative_amounts`:
   ```yaml
   - name: value_range
     parameters:
       min_value: 0
       max_value: 50000  # Increase max order value
   ```
4. **Add/remove status values** in the `allowed_values` list of `valid_status`
5. **Add additional checks** as needed (e.g., date range, foreign key integrity)

## Integration with CI/CD

Add this check to your data pipeline:

```yaml
# GitHub Actions example: a nonzero exit code (3 for threshold violations)
# fails the step.
- name: Validate order data
  run: |
    heldtospec -c examples/real-world/ecommerce/config.yaml --format json --out results.json
```

## Related examples

- [Finance example](../finance/) - Transaction data validation
- [Healthcare example](../healthcare/) - Patient records with PII detection
- [IoT example](../iot/) - Time-series sensor data validation
