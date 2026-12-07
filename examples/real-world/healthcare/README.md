# Healthcare patient records example

This example demonstrates HeldToSpec's data quality validation for healthcare patient records,
with focus on **PII detection/validation**, **date consistency**, and **regulatory compliance patterns**.

## Scenario

A healthcare system receives patient admission records that need validation before processing.
The data includes:
- Patient demographics (name, DOB, contact info)
- Protected Health Information (PHI) and PII (SSN, email, phone)
- Clinical data (diagnosis codes, physicians, departments)
- Temporal data (admission and discharge dates)

## Data quality challenges

Healthcare data has unique validation requirements:

1. **PII Format Validation**: SSN, email, and phone must follow expected patterns
2. **Date Consistency**: Discharge date cannot be before admission date
3. **Completeness**: Critical fields (patient ID, dates) must be present
4. **Code Validation**: ICD-10 diagnosis codes must follow proper format
5. **Uniqueness**: Patient IDs must be unique

## Sample data issues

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

## Running the example

From the repository root:

```bash
# Run all validations
heldtospec -c examples/real-world/healthcare/config.yaml

# Get JSON output for integration
heldtospec -c examples/real-world/healthcare/config.yaml --format json

# Profile the data first
heldtospec profile examples/real-world/healthcare/patients.csv
```

## Validation checks

### 1. Completeness check
Verifies critical fields have no null values:
- Patient ID, names, dates
- Flags fields exceeding 5% null threshold

### 2. SSN format validation
Validates Social Security Numbers match `XXX-XX-XXXX` pattern:
```yaml
pattern: "^\\d{3}-\\d{2}-\\d{4}$"
```

### 3. Email format validation
Uses the built-in `email_format` metric, a practical approximation of email
address syntax rather than full RFC 5322 validation.

### 4. Phone format validation
Validates US phone number format `XXX-XXX-XXXX`:
```yaml
pattern: "^\\d{3}-\\d{3}-\\d{4}$"
```

### 5. Date consistency
```yaml
checks:
  - name: expr_check
    parameters:
      expression: "discharge_date IS NULL OR discharge_date >= admission_date"
      mode: boolean
thresholds:
  expr_check: {min: 100.0}
```

### 6. ICD-10 code validation
```yaml
- name: regex_match
  parameters:
    pattern: "^[A-Z]\\d{2}(\\.\\d{1,4})?$"
```

### Check 7: patient ID uniqueness
Verifies 100% uniqueness of patient identifiers.

## Expected results

Running this example should show:
- ~10% null rate for `discharge_date` (some patients still admitted - threshold violation!)
- ~5% null rate for SSN, DOB, phone (some missing data)
- ~95% SSN format compliance (one invalid format)
- ~90% phone format compliance (P016 malformed number)
- 100% patient ID uniqueness
- Email validation catching invalid formats

## HIPAA considerations

This example uses **synthetic data** for demonstration. In production:

1. **Control logs and outputs** - keep reports aggregate-only and avoid metrics
   that include sample rows when processing PII
2. **Encrypt at rest** - Use encrypted storage for patient data
3. **Access control** - Limit who can run validation reports
4. **Audit trails** - Log who runs quality checks and when
5. **De-identification** - Consider validating de-identified data when possible

## Extending this example

### Add new validations

```yaml
# Admission/discharge ordering
- name: date_order
  dataset: patients
  scope: table
  checks:
    - name: expr_check
      parameters:
        expression: "discharge_date IS NULL OR discharge_date >= admission_date"
        mode: boolean
  thresholds:
    expr_check: {min: 100.0}

# Insurance ID format
- name: insurance_validation
  dataset: patients
  scope: each_column
  column_metrics:
    - cols: [insurance_id]
      metrics:
        - name: regex_match
          parameters:
            pattern: "^INS-\\d{3}$"
  thresholds:
    regex_match: {min: 100.0}
```

### Cross-table validation

For multi-table scenarios (patients + encounters + claims):

```yaml
data_sources:
  - name: patients
    files: [...]
  - name: encounters
    files: [...]
    
analysis_tasks:
  - name: encounters_patient_fk
    dataset: encounters
    scope: table
    references:
      patients: patients
    checks:
      - name: referential_integrity
        parameters:
          column: patient_id
          parent: patients
          parent_column: patient_id
    thresholds:
      referential_integrity: {min: 1.0}
```

## Related examples

- [E-commerce](../ecommerce/) - Order validation with price ranges
- [Finance](../finance/) - Transaction data with balance checks
- [IoT](../iot/) - Time-series with gap detection
