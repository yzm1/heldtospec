# Planning Document: Built-in Metrics Documentation (Task 5.1.4)

**Task ID:** 5.1.4  
**Objective:** Create comprehensive `docs/METRICS.md` documenting all built-in metrics with parameters, usage, and examples  
**Context:** Phase 3 completed with 6 new parameterized metrics; need to document all 20+ metrics across all modules  
**Dependencies:** Task 3.3.12 (completed - comprehensive tests for all new metrics)

---

## 1. Problem Analysis

### Current State
- **Metrics Modules:** 7 modules in `src/metrics/`
  - `basic_stats.py`: Statistical metrics (13 metrics, 1 parameterized)
  - `completeness.py`: Data coverage (2 metrics)
  - `validity_checks.py`: Quality/validation (8 metrics, 4 parameterized)
  - `consistency_checks.py`: Cross-column consistency (1 metric)
  - `stability_checks.py`: Temporal stability (1 metric)
  - `pearson_r.py`: Correlation analysis (1 metric)
  - `convergence.py`, `linreg_r2.py`: Empty (future work)

- **Parameterized Metrics:** 5 metrics with `param_schema`
  - `column_percentile(p)` - percentile to compute
  - `regex_match(pattern, case_sensitive)` - pattern matching
  - `range_check(min, max)` - numeric range validation
  - `enum_check(allowed)` - allowed values check
  - `unique_key_check(columns)` - key constraint validation

- **Non-parameterized:** 21 metrics using class-based registration

### Gap
- No centralized documentation listing all metrics
- Users don't know what metrics are available without reading source code
- Parameter requirements not documented
- No usage examples showing how to configure metrics in YAML

---

## 2. Design Decisions

### Documentation Structure
```markdown
# Built-in Metrics Reference

## Overview
- Categorized by module/purpose
- Parameterized metrics highlighted with parameter tables
- YAML configuration examples for each category

## Categories
1. Basic Statistics (column-level aggregations)
2. Completeness (coverage, cardinality, duplicates)
3. Validity (type checks, range checks, pattern matching)
4. Consistency (cross-column relationships)
5. Stability (temporal/cross-run analysis)
6. Correlation (predictor relationships)

## Metric Entries
Each metric includes:
- Name (as used in YAML)
- Description
- Applies to: (data types, view strategies)
- Parameters: (if parameterized)
- Returns: (data type and semantics)
- Example: (YAML configuration)
```

### Parameter Documentation Format
For parameterized metrics:
```markdown
**Parameters:**
| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| p    | int  | Yes      | -       | Percentile (0-100) |
```

### YAML Example Format
```yaml
metrics:
  - column_percentile:
      p: 95
  - regex_match:
      pattern: "^[A-Z]{3}-\\d{4}$"
      case_sensitive: true
```

---

## 3. Implementation Plan

### Phase 1: Structure and Overview
1. Create `docs/METRICS.md` with table of contents
2. Write overview section explaining metric categories
3. Add section on parameterized vs. non-parameterized metrics

### Phase 2: Basic Statistics
1. Document 13 statistical metrics
2. Highlight `column_percentile` as parameterized
3. Add YAML examples for common use cases:
   - Null percentage thresholds
   - Statistical outliers (mean ± 3*stddev)
   - Custom percentiles (p25, p75)

### Phase 3: Completeness
1. Document `duplicate_row_count`
2. Document `column_cardinality`
3. Examples for data quality checks

### Phase 4: Validity Checks
1. Document 8 validity metrics
2. Emphasize 4 parameterized metrics:
   - `regex_match` with case sensitivity
   - `range_check` with min/max bounds
   - `enum_check` with allowed values
   - `unique_key_check` with column lists
3. Domain-specific examples:
   - TRL scores (1-9 range)
   - Adoption categories (enum)
   - Type mismatches (numeric strings)

### Phase 5: Consistency and Stability
1. Document `judge_expert_score_consistency`
2. Document `cross_run_output_stability` with capability requirements
3. Examples for multi-column analysis

### Phase 6: Correlation
1. Document `pearson_r`
2. Example for predictor-target relationships

### Phase 7: Reference Tables
1. Quick reference table: all metrics alphabetically
2. Parameterized metrics table
3. View strategy compatibility matrix

---

## 4. Testing Strategy

### Verification Steps
1. **Accuracy Check:** Compare doc against actual metric signatures in code
2. **YAML Validation:** Test example configs with `quivra run`
3. **Completeness:** Ensure all registered metrics are documented
4. **Parameter Validation:** Verify param_schema matches documentation

### Manual Review
- Check that all 26 metrics are listed
- Verify parameter types match `param_schema` definitions
- Confirm examples are syntactically valid YAML
- Test that code examples run without errors

---

## 5. Success Criteria

1. ✅ All 26 built-in metrics documented
2. ✅ Parameterized metrics (5) have parameter tables
3. ✅ Each category has at least one YAML example
4. ✅ Documentation includes quick reference table
5. ✅ Examples validated against current codebase
6. ✅ Cross-references to CUSTOM_METRICS.md for extension

---

## 6. Open Questions

1. **Alphabetical vs. Category Ordering?**
   - Decision: Use category-first with alphabetical quick reference table

2. **Include Return Value JSON Examples?**
   - Decision: Yes for complex returns (dict types like `judge_expert_score_consistency`)

3. **Document Capability Requirements?**
   - Decision: Yes, note when metrics require specific view strategies

---

## 7. Risks and Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Metric signatures change in future | Medium | Medium | Add note to keep docs synced with code |
| Users confused by parameterized syntax | Low | Medium | Include both simple and parameterized examples |
| Examples become outdated | Medium | Low | Test examples as part of verification |

---

## Next Steps
1. Create `docs/METRICS.md` with full structure
2. Populate all sections with metric documentation
3. Add YAML examples for each category
4. Cross-reference with `CUSTOM_METRICS.md` (task 5.1.5)
