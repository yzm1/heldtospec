# ML pipeline feature store validation example

This example demonstrates data quality validation for ML feature stores using HeldToSpec.

## Overview

ML pipelines require rigorous feature validation to ensure model training and inference quality. Poor data quality in feature stores can lead to model degradation, data leakage, or training failures. This example showcases validation checks commonly applied to production ML systems.

## Sample data

The `features.csv` file contains 30 customer feature records with intentional data quality issues:

| Issue | Record | Description |
|-------|--------|-------------|
| **Missing credit_score** | F008 | Null value in numeric feature |
| **Invalid credit_score** | F017 | -50 (impossible FICO score, valid range: 300-850) |
| **Inactive but transacting** | F009 | is_active=0 but 8 transactions in the last 30 days |
| **Newest accounts** | F017, F009 | Youngest accounts in the set (155 and 180 days) with low engagement |

## Validation checks

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Feature ID completeness | `column_null_percentage` | max: 0% | All records need IDs |
| Critical features | `column_null_percentage` | max: 2% | Core features for training |
| Feature ID uniqueness | `column_uniqueness_percentage` | min: 100% | No duplicate records |
| **Credit score range** | `column_min`/`column_max` | 300-850 | Valid FICO range |
| Age range | `column_min`/`column_max` | 18-120 | Reasonable age bounds |
| Income positive | `column_min` | min: 0 | No negative income |
| Boolean features | `column_min`/`column_max` | 0-1 | Valid binary encoding |
| Segment validation | `regex_match` | min: 100% | Known segment values |
| Region validation | `regex_match` | min: 100% | Known region values |
| Train/test split | `regex_match` | min: 100% | Valid split labels |
| Feature variance | `column_stddev` | min: 1.0 | Detect constant features |

## Running the example

From the repository root:

```bash
# Run validation
heldtospec -c examples/real-world/ml-pipeline/config.yaml

# Output detailed JSON report
heldtospec -c examples/real-world/ml-pipeline/config.yaml --format json --out results.json
```

## Expected results

The validation will detect **2 threshold violations**:

1. **Credit score null**: 3.33% missing (exceeds 2% threshold)
2. **Credit score minimum**: -50 (below FICO minimum of 300)

## Use cases

This example is applicable for:

- **Feature stores**: Databricks Feature Store, Feast, Tecton
- **ML platforms**: SageMaker, Vertex AI, MLflow
- **Model training pipelines**: Validate features before training
- **Model inference**: Validate input features at serving time
- **Data drift detection**: Compare feature distributions over time
- **Feature engineering**: Validate derived features

## Data model

| Column | Type | Description |
|--------|------|-------------|
| feature_id | string | Unique feature record ID (F001-F030) |
| customer_id | string | Customer identifier (C1001-C1030) |
| age | int | Customer age (18+) |
| income | float | Annual income |
| credit_score | int | FICO credit score (300-850) |
| account_age_days | int | Days since account creation |
| transaction_count_30d | int | Transactions in last 30 days |
| avg_transaction_amount | float | Average transaction value |
| total_balance | float | Current account balance |
| num_products | int | Number of products held |
| is_active | int | Active customer flag (0/1) |
| last_login_days | int | Days since last login |
| email_verified | int | Email verified flag (0/1) |
| phone_verified | int | Phone verified flag (0/1) |
| region | string | Geographic region (NORTH/SOUTH/EAST/WEST) |
| segment | string | Customer segment (BASIC/STANDARD/PREMIUM/VIP) |
| created_at | date | Feature record creation date |
| split | string | Train/test split assignment |

## ML-specific considerations

### Data leakage prevention
- Validate that features don't contain future information
- Check temporal ordering of feature timestamps
- Verify train/test splits don't overlap

### Feature distribution monitoring
```yaml
# Example: Monitor feature distribution statistics
- name: income_distribution
  dataset: features
  scope: each_column
  column_metrics:
    - cols: ["income"]
      metrics:
        - column_mean
        - column_stddev
        - column_percentile
```

### Drift detection
- Compare current feature statistics against baseline
- Monitor for distribution shifts using diff mode
- Alert on significant variance changes

## Extending this example

Consider adding:

- **Cross-feature validation**: Verify feature relationships
- **Outlier detection**: Flag extreme values using z-scores
- **Cardinality checks**: Monitor categorical feature cardinality
- **Correlation validation**: Check expected feature correlations
- **Schema evolution**: Track feature additions/removals
