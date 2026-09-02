# Finance Transaction Data Validation Example

This example demonstrates data quality validation for financial transaction data using HeldToSpec.

## Overview

Financial transaction data requires rigorous validation to ensure data integrity, detect potential fraud, and maintain regulatory compliance. This example showcases validation checks commonly applied to banking and payment transaction datasets.

## Sample Data

The `transactions.csv` file contains 30 sample transactions with intentional data quality issues:

| Issue | Row | Description |
|-------|-----|-------------|
| Negative amount | TXN012 | -50.00 (refund recorded as negative) |
| Zero amount | TXN017 | 0.00 (monthly fee waived?) |
| **Negative balance** | TXN023 | -12500.00 balance after transaction (overdraft!) |
| Invalid currency | TXN024 | "XXX" instead of valid ISO 4217 code |
| Missing type | TXN025 | Null transaction_type field |
| Fraud flags | TXN008, TXN023 | Transactions flagged for potential fraud |

## Validation Checks

| Check | Metric | Threshold | Purpose |
|-------|--------|-----------|---------|
| Transaction ID completeness | `column_null_percentage` | max: 0% | Ensure all transactions have IDs |
| Transaction type presence | `column_null_percentage` | max: 2% | Flag missing transaction types |
| Transaction ID uniqueness | `column_uniqueness_percentage` | min: 100% | No duplicate transaction IDs |
| Currency code format | `regex_match` | min: 95% | Validate ISO 4217 currency codes |
| Transaction type validity | `regex_match` | min: 95% | Ensure valid transaction types |
| Amount range | `column_min`/`column_max` | -10K to 100K | Flag extreme amounts |
| **Negative balance detection** | `column_min` | min: 0 | Detect overdraft conditions |
| Status validation | `regex_match` | min: 100% | All statuses must be valid |
| Fraud flag monitoring | `regex_match` | max: 5% | Alert on high fraud rate |
| Account ID format | `regex_match` | min: 100% | Validate account ID format |

## Running the Example

From the repository root:

```bash
# Run validation
heldtospec -c examples/real-world/finance/config.yaml

# Output as JSON for processing
heldtospec -c examples/real-world/finance/config.yaml --format json --out results.json
```

## Expected Results

The validation will detect **2 threshold violations**:

1. **Transaction type completeness**: 3.33% null (exceeds 2% max)
2. **Negative balance**: -12,500 minimum balance (violates min: 0 threshold)

## Use Cases

This example is applicable for:

- **Banking systems**: Validate transaction logs, detect overdrafts
- **Payment processors**: Ensure transaction integrity
- **Fintech applications**: Monitor for anomalies in payment data
- **Regulatory compliance**: Audit trail validation (SOX, PCI-DSS)
- **Fraud detection pipelines**: Monitor fraud flag rates

## Data Model

| Column | Type | Description |
|--------|------|-------------|
| transaction_id | string | Unique transaction identifier (TXN001-TXN030) |
| account_id | string | Account identifier (ACC100-ACC103) |
| transaction_date | datetime | Timestamp of transaction |
| transaction_type | string | DEBIT, CREDIT, WITHDRAWAL, DEPOSIT, TRANSFER, FEE, REFUND |
| amount | float | Transaction amount |
| currency | string | ISO 4217 currency code (USD, EUR, GBP) |
| balance_after | float | Account balance after transaction |
| counterparty_account | string | Target/source account for transfers |
| description | string | Transaction description |
| status | string | COMPLETED, PENDING, FAILED, CANCELLED, REVERSED |
| fraud_flag | boolean | Whether flagged for potential fraud |

## Extending This Example

Consider adding:
- **Cross-table validation**: Verify counterparty_account exists in accounts table
- **Time-based checks**: Transaction ordering, business hours validation
- **Balance reconciliation**: Running balance calculation verification
- **Velocity checks**: Transaction frequency anomaly detection
