# Healthcare Patient Records Example

This example demonstrates Quivra's data quality validation for healthcare patient records,
with focus on **PII detection/validation**, **date consistency**, and **regulatory compliance patterns**.

## Scenario

A healthcare system receives patient admission records that need validation before processing.
The data includes:
- Patient demographics (name, DOB, contact info)
- Protected Health Information (PHI) and PII (SSN, email, phone)
- Clinical data (diagnosis codes, physicians, departments)
- Temporal data (admission and discharge dates)

## Data Quality Challenges

Healthcare data has unique validation requirements:

1. **PII Format Validation**: SSN, email, and phone must follow expected patterns
2. **Date Consistency**: Discharge date cannot be before admission date
3. **Completeness**: Critical fields (patient ID, dates) must be present
4. **Code Validation**: ICD-10 diagnosis codes must follow proper format
5. **Uniqueness**: Patient IDs must be unique

## Sample Data Issues

The included `patients.csv` file intentionally contains these quality issues for demonstration:

| Row | Issue | Field | Problem |
|-----|-------|-------|---------|
| P004 | Missing SSN | `ssn` | Null value (minor patient?) |
| P006 | Missing phone | `phone` | Null value |
| P007 | Missing discharge | `discharge_date` | Null (still admitted) |
| P013 | Missing DOB | `date_of_birth` | Null value |
| P014 | Date inconsistency | dates | Discharge before admission |
| P016 | Bad phone format | `phone` | `5551234` instead of `555-123-4567` |
| P020 | Missing discharge | `discharge_date` | Null (still admitted) |
| P021 | Invalid data | multiple | Invalid date, SSN, email formats |

## Running the Example

From the repository root:

```bash
# Run all validations
quivra -c examples/real-world/healthcare/config.yaml

# Get JSON output for integration
quivra -c examples/real-world/healthcare/config.yaml --format json

# Profile the data first
quivra profile examples/real-world/healthcare/patients.csv
```

## Validation Checks

### 1. Completeness Check
Verifies critical fields have no null values:
- Patient ID, names, dates
- Flags fields exceeding 5% null threshold

### 2. SSN Format Validation
Validates Social Security Numbers match `XXX-XX-XXXX` pattern:
```yaml
pattern: "^\\d{3}-\\d{2}-\\d{4}$"
```

### 3. Email Format Validation
Uses built-in `email_format` metric for RFC-compliant email validation.

### 4. Phone Format Validation
Validates US phone number format `XXX-XXX-XXXX`:
```yaml
pattern: "^\\d{3}-\\d{3}-\\d{4}$"
```

### 5. Date Consistency
~~Currently not implemented - would use expression check for production:~~
```yaml
# Future: Check discharge_date >= admission_date
default_metrics:
  - name: expr_check
    parameters:
      expr: "discharge_date >= admission_date"
```

### 6. ICD-10 Code Validation
~~Currently not implemented - would validate diagnosis codes:~~
```yaml
# Future: Validate ICD-10 format
- name: regex_match
  parameters:
    pattern: "^[A-Z]\\d{2}\\.?\\d*[A-Z]?$"
```

### 7. Patient ID Uniqueness
Verifies 100% uniqueness of patient identifiers.

## Expected Results

Running this example should show:
- ~10% null rate for `discharge_date` (some patients still admitted - threshold violation!)
- ~5% null rate for SSN, DOB, phone (some missing data)
- ~95% SSN format compliance (one invalid format)
- ~90% phone format compliance (P016 malformed number)
- 100% patient ID uniqueness
- Email validation catching invalid formats

## HIPAA Considerations

This example uses **synthetic data** for demonstration. In production:

1. **Never log PII** - Quivra reports aggregate metrics, not individual values
2. **Encrypt at rest** - Use encrypted storage for patient data
3. **Access control** - Limit who can run validation reports
4. **Audit trails** - Log who runs quality checks and when
5. **De-identification** - Consider validating de-identified data when possible

## Extending This Example

### Add New Validations

```yaml
# Age validation (must be > 0)
- name: age_check
  scope: table
  default_metrics:
    - metric: expr_check
      params:
        expr: "date_of_birth < current_date()"

# Insurance ID format
- name: insurance_validation
  column_metrics:
    - cols: ["insurance_id"]
      metrics:
        - metric: regex_match
          params:
            pattern: "^INS-\\d{3}$"
```

### Cross-Table Validation

For multi-table scenarios (patients + encounters + claims):

```yaml
data_sources:
  - name: patients
    files: [...]
  - name: encounters
    files: [...]
    
analysis_tasks:
  - name: referential_integrity
    scope: table
    references:
      - from: encounters.patient_id
        to: patients.patient_id
```

## Related Examples

- [E-commerce](../ecommerce/) - Order validation with price ranges
- [Finance](../finance/) - Transaction data with balance checks
- [IoT](../iot/) - Time-series with gap detection
