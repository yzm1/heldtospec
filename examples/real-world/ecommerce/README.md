# E-commerce Order Data Validation Example

This example demonstrates how to use HeldToSpec to validate e-commerce order data with real-world data quality requirements.

## Scenario

An e-commerce platform exports daily order data that needs validation before being loaded into a data warehouse. The validation ensures:

1. **Required fields** are always present
2. **Monetary values** are within valid ranges (no negatives, reasonable limits)
3. **Status codes** match the expected enum values
4. **Currency codes** are valid ISO formats
5. **Order IDs** are unique (no duplicates)

## Files

| File | Description |
|------|-------------|
| `orders.csv` | Sample order data with intentional quality issues |
| `config.yaml` | HeldToSpec configuration with validation rules |

## Running the Example

```bash
# From the repository root
heldtospec -c examples/real-world/ecommerce/config.yaml
```

## Expected Output

The config runs quality metrics on all columns. Key findings in the sample data:

| Column | Metric | Value | Issue |
|--------|--------|-------|-------|
| `customer_id` | null % | 5% | Missing customer ID (row 11) |
| `order_date` | null % | 5% | Missing order date (row 13) |
| `total_amount` | min | -50 | Negative price (row 14) |
| `total_amount` | max | 9999.99 | Potential outlier (row 19) |

## Expected Issues

The sample data intentionally contains quality issues that HeldToSpec should detect:

| Row | Issue | Field | Problem |
|-----|-------|-------|---------|
| 11 | Missing customer_id | `customer_id` | NULL value |
| 13 | Missing order_date | `order_date` | NULL value |
| 14 | Invalid price | `total_amount` | Negative value (-50.00) |
| 15 | Invalid status | `status` | "invalid_status" not in enum |

## Data Quality Checks

### 1. Null Percentage Check
Calculates null percentage for all columns. Threshold set to 5% - any higher triggers a failure.

### 2. Numeric Range Metrics
For numeric columns (`total_amount`, `discount_amount`, `items_count`):
- `column_min` - Detect negative values
- `column_max` - Detect outliers
- `column_mean` - Statistical overview

### 3. Uniqueness Check
Calculates uniqueness percentage - useful for identifying potential key columns.

## Customizing for Your Data

To adapt this example for your own e-commerce data:

1. **Update file paths** in `config.yaml` to point to your data
2. **Adjust column names** to match your schema
3. **Modify thresholds** based on your business rules:
   ```yaml
   - column_max:
       threshold: 50000  # Increase max order value
   ```
4. **Add/remove status values** in the enum check
5. **Add additional checks** as needed (e.g., date range, foreign key integrity)

## Integration with CI/CD

Add this check to your data pipeline:

```yaml
# GitHub Actions example
- name: Validate order data
  run: |
    heldtospec -c examples/real-world/ecommerce/config.yaml --format json > results.json
    if grep -q '"passed": false' results.json; then
      echo "Data quality check failed!"
      exit 1
    fi
```

## Related Examples

- [Finance example](../finance/) - Transaction data validation
- [Healthcare example](../healthcare/) - Patient records with PII detection
- [IoT example](../iot/) - Time-series sensor data validation
