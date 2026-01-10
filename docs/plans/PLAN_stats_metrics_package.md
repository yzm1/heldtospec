# Statistical Metrics Package Plan

**Task ID**: 12.3  
**Status**: Planning  
**Author**: A1  
**Created**: 2026-01-09  
**Complexity**: Medium  

---

## 1. Overview

### 1.1 Problem Statement

Data quality validation often requires statistical hypothesis testing and advanced analytics beyond basic descriptive statistics. Users need to:

- Perform rigorous statistical tests on data distributions
- Detect anomalies using statistical methods
- Compare datasets with proper significance testing
- Validate data assumptions for downstream analytics

### 1.2 Proposed Solution

Create an optional statistical metrics package (`quivra[stats]`) that provides rigorous statistical validation checks.

```bash
# Installation
pip install quivra[stats]
```

### 1.3 Goals

1. **Statistical Rigor**: Proper hypothesis testing with p-values
2. **Distribution Analysis**: Test assumptions about data distributions
3. **Comparison Testing**: Compare datasets with statistical significance
4. **Anomaly Detection**: Identify outliers using statistical methods

---

## 2. Metrics Catalog

### 2.1 Distribution Tests

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `normality_test` | Test if data follows normal distribution | p-value |
| `uniformity_test` | Test if data is uniformly distributed | p-value |
| `exponential_test` | Test if data follows exponential distribution | p-value |
| `poisson_test` | Test if count data follows Poisson distribution | p-value |
| `distribution_fit` | Best-fit distribution from candidates | Distribution + params |

### 2.2 Comparison Tests

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `t_test` | Two-sample t-test for means | p-value + effect size |
| `mann_whitney_u` | Non-parametric comparison | p-value |
| `ks_two_sample` | Compare two distributions | p-value + statistic |
| `chi_square_independence` | Test categorical independence | p-value |
| `anova_one_way` | Compare means across groups | p-value + F-statistic |
| `levene_test` | Test variance homogeneity | p-value |

### 2.3 Correlation & Association

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `pearson_correlation` | Linear correlation with p-value | r, p-value |
| `spearman_correlation` | Rank correlation with p-value | rho, p-value |
| `kendall_tau` | Ordinal correlation | tau, p-value |
| `cramers_v` | Categorical association | V statistic |
| `partial_correlation` | Correlation controlling for confounders | r, p-value |
| `autocorrelation` | Time series autocorrelation | ACF values |

### 2.4 Outlier Detection

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `grubbs_test` | Single outlier detection | Boolean + p-value |
| `mad_outliers` | Median absolute deviation outliers | Count |
| `dbscan_outliers` | Density-based outlier detection | Count |
| `isolation_forest` | Isolation forest anomalies | Anomaly scores |
| `mahalanobis_distance` | Multivariate outlier detection | Distances |

### 2.5 Stationarity & Trends

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `adf_test` | Augmented Dickey-Fuller stationarity test | p-value |
| `kpss_test` | KPSS stationarity test | p-value |
| `mann_kendall_trend` | Monotonic trend detection | p-value + direction |
| `seasonal_decomposition` | Extract seasonal components | Components |

### 2.6 Sample Size & Power

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `sample_size_check` | Minimum samples for significance | Pass/fail |
| `power_analysis` | Statistical power for given effect | Power value |
| `effect_size` | Cohen's d or other effect measures | Effect size |

---

## 3. Technical Design

### 3.1 Package Structure

```
src/quivra/stats/
├── __init__.py              # Public API, metric registration
├── base.py                  # Base classes and protocols
├── distribution_tests.py    # Distribution fitting and tests
├── comparison_tests.py      # Two-sample and multi-sample tests
├── correlation.py           # Correlation and association
├── outliers.py              # Outlier detection methods
├── timeseries.py            # Stationarity and trend tests
├── power.py                 # Sample size and power analysis
└── utils.py                 # Statistical utilities
```

### 3.2 Dependencies

```toml
# pyproject.toml
[project.optional-dependencies]
stats = [
    "scipy>=1.10.0",           # Core statistical tests
    "statsmodels>=0.14.0",     # Advanced statistics
    "scikit-learn>=1.3",       # ML-based outlier detection
]
```

### 3.3 Core API

```python
# src/quivra/stats/__init__.py

from quivra.registry import register
from scipy import stats


@register("normality_test")
def normality_test(
    data: pl.DataFrame,
    column: str,
    test: str = "shapiro",  # "shapiro", "dagostino", "anderson"
) -> float:
    """
    Test if data follows normal distribution.
    
    Args:
        data: DataFrame to analyze
        column: Column name
        test: Which normality test to use
        
    Returns:
        p-value (higher = more likely normal)
    """
    values = data[column].drop_nulls().to_numpy()
    
    if test == "shapiro":
        stat, pvalue = stats.shapiro(values)
    elif test == "dagostino":
        stat, pvalue = stats.normaltest(values)
    elif test == "anderson":
        result = stats.anderson(values)
        # Convert to approximate p-value
        pvalue = _anderson_to_pvalue(result)
    
    return pvalue


@register("t_test")
def t_test(
    data: pl.DataFrame,
    column: str,
    group_column: str,
    alternative: str = "two-sided",
) -> dict:
    """
    Two-sample t-test comparing means across groups.
    
    Returns:
        dict with p-value, t-statistic, effect_size (Cohen's d)
    """
    groups = data.group_by(group_column).agg(pl.col(column).alias("values"))
    group_values = groups["values"].to_list()
    
    if len(group_values) != 2:
        raise ValueError("t_test requires exactly 2 groups")
    
    t_stat, pvalue = stats.ttest_ind(
        group_values[0], 
        group_values[1],
        alternative=alternative,
    )
    
    # Cohen's d
    pooled_std = np.sqrt(
        (np.std(group_values[0])**2 + np.std(group_values[1])**2) / 2
    )
    cohens_d = (np.mean(group_values[0]) - np.mean(group_values[1])) / pooled_std
    
    return {
        "p_value": pvalue,
        "t_statistic": t_stat,
        "effect_size": cohens_d,
    }


@register("grubbs_test")
def grubbs_test(
    data: pl.DataFrame,
    column: str,
    alpha: float = 0.05,
) -> dict:
    """
    Grubbs test for single outlier detection.
    
    Returns:
        dict with is_outlier, p_value, outlier_value
    """
    from scipy.stats import t as t_dist
    
    values = data[column].drop_nulls().to_numpy()
    n = len(values)
    mean = np.mean(values)
    std = np.std(values, ddof=1)
    
    # Find most extreme value
    max_dev = np.max(np.abs(values - mean))
    g_stat = max_dev / std
    
    # Critical value
    t_crit = t_dist.ppf(1 - alpha / (2 * n), n - 2)
    g_crit = ((n - 1) / np.sqrt(n)) * np.sqrt(t_crit**2 / (n - 2 + t_crit**2))
    
    is_outlier = g_stat > g_crit
    outlier_idx = np.argmax(np.abs(values - mean))
    
    return {
        "is_outlier": is_outlier,
        "g_statistic": g_stat,
        "critical_value": g_crit,
        "outlier_value": values[outlier_idx],
    }
```

### 3.4 Configuration Example

```yaml
# Statistical validation config
sources:
  - name: experiment_data
    files:
      - alias: results
        path: ab_test_results.parquet

validate:
  - task_name: distribution_checks
    dataset: experiment_data
    scope: each_column
    columns: [conversion_rate, revenue]
    checks:
      - normality_test
    params:
      normality_test:
        test: shapiro
    thresholds:
      normality_test:
        min: 0.05  # Reject H0 if p < 0.05 (not normal)

  - task_name: ab_test_significance
    dataset: experiment_data
    scope: full_table
    checks:
      - t_test
      - chi_square_independence
    params:
      t_test:
        column: revenue
        group_column: variant
        alternative: two-sided
      chi_square_independence:
        column_a: variant
        column_b: converted
    thresholds:
      t_test:
        p_value:
          max: 0.05  # Significant if p < 0.05
        effect_size:
          min: 0.2  # Minimum practical significance

  - task_name: outlier_detection
    dataset: experiment_data
    scope: each_column
    columns: [revenue, session_duration]
    checks:
      - mad_outliers
      - grubbs_test
    thresholds:
      mad_outliers:
        max: 5  # Max 5 outliers per column
```

---

## 4. Implementation Plan

### Phase 1: Core Infrastructure (Week 1)

1. Create package structure
2. Add optional dependencies
3. Implement base test result classes
4. Create statistical utility functions

### Phase 2: Distribution Tests (Week 2)

1. Implement `normality_test`
2. Implement `uniformity_test`
3. Implement `distribution_fit`
4. Add comprehensive documentation

### Phase 3: Comparison Tests (Week 3)

1. Implement `t_test`
2. Implement `mann_whitney_u`
3. Implement `chi_square_independence`
4. Implement `anova_one_way`

### Phase 4: Correlation & Outliers (Week 4)

1. Implement correlation metrics
2. Implement `grubbs_test`
3. Implement `mad_outliers`
4. Implement `isolation_forest`

### Phase 5: Documentation & Examples (Week 5)

1. Write user guide: `docs/STATS_METRICS.md`
2. Create examples: `examples/stats/`
3. Add interpretation guides
4. Document statistical assumptions

---

## 5. Use Cases

### 5.1 A/B Test Analysis

Validate experiment results:

```yaml
validate:
  - task_name: ab_test_validation
    dataset: experiment_results
    checks:
      - t_test
      - sample_size_check
    params:
      t_test:
        column: conversion_rate
        group_column: variant
      sample_size_check:
        effect_size: 0.05  # 5% minimum detectable effect
        power: 0.8
    thresholds:
      t_test:
        p_value:
          max: 0.01  # 99% confidence
```

### 5.2 Data Quality Profiling

Profile data distributions:

```yaml
validate:
  - task_name: distribution_profile
    dataset: customer_data
    scope: each_column
    checks:
      - normality_test
      - distribution_fit
      - mad_outliers
    thresholds:
      mad_outliers:
        max: 10  # Flag columns with >10 outliers
```

### 5.3 Time Series Validation

Validate time series properties:

```yaml
validate:
  - task_name: timeseries_checks
    dataset: sales_data
    checks:
      - adf_test
      - mann_kendall_trend
      - autocorrelation
    params:
      adf_test:
        column: daily_revenue
        regression: "ct"  # Constant + trend
      autocorrelation:
        column: daily_revenue
        lags: [1, 7, 30]  # Daily, weekly, monthly
    thresholds:
      adf_test:
        max: 0.05  # Stationary if p < 0.05
```

### 5.4 Feature Correlation Analysis

Validate feature relationships:

```yaml
validate:
  - task_name: correlation_matrix
    dataset: features
    checks:
      - pearson_correlation
      - spearman_correlation
    params:
      pearson_correlation:
        column_pairs:
          - [feature_a, feature_b]
          - [feature_c, feature_d]
    thresholds:
      pearson_correlation:
        max: 0.9  # Flag high correlations (multicollinearity)
```

---

## 6. Statistical Considerations

### 6.1 Multiple Testing Correction

When running many tests, apply corrections:

```yaml
params:
  normality_test:
    correction: "bonferroni"  # or "fdr", "holm"
    family_size: 10  # Number of tests in family
```

### 6.2 Effect Size Interpretation

| Metric | Small | Medium | Large |
|--------|-------|--------|-------|
| Cohen's d | 0.2 | 0.5 | 0.8 |
| Pearson r | 0.1 | 0.3 | 0.5 |
| Cramér's V | 0.1 | 0.3 | 0.5 |
| Odds Ratio | 1.5 | 2.5 | 4.0 |

### 6.3 Sample Size Guidelines

| Test | Minimum | Recommended |
|------|---------|-------------|
| t-test | 30 | 100+ |
| Chi-square | 5/cell | 20+/cell |
| Correlation | 30 | 100+ |
| Normality | 50 | 200+ |

### 6.4 Assumptions Checking

Each test documents its assumptions:

```yaml
validate:
  - task_name: t_test_with_checks
    checks:
      - levene_test  # Homogeneity of variance
      - normality_test  # Normality assumption
      - t_test
```

---

## 7. Result Interpretation

### 7.1 Structured Output

```json
{
  "metric": "t_test",
  "column": "revenue",
  "groups": ["control", "treatment"],
  "result": {
    "p_value": 0.023,
    "t_statistic": 2.31,
    "effect_size": 0.45,
    "interpretation": "Statistically significant difference (p=0.023) with medium effect size (d=0.45)"
  },
  "passed": true
}
```

### 7.2 Interpretation Helpers

```python
def interpret_effect_size(d: float) -> str:
    if abs(d) < 0.2:
        return "negligible"
    elif abs(d) < 0.5:
        return "small"
    elif abs(d) < 0.8:
        return "medium"
    else:
        return "large"
```

---

## 8. Testing Strategy

### 8.1 Unit Tests

- Test against known distributions (scipy reference)
- Verify p-value calculations match published tables
- Test edge cases (small samples, constant values)

### 8.2 Property-Based Tests

```python
@given(arrays=...)
def test_normality_on_normal_data(arrays):
    """Normal data should pass normality test."""
    normal_data = np.random.normal(0, 1, 1000)
    result = normality_test(normal_data)
    assert result > 0.05  # Should not reject H0
```

### 8.3 Integration Tests

- End-to-end statistical workflows
- Real-world dataset validations
- Performance benchmarks

---

## 9. Success Metrics

1. **Accuracy**: Match scipy/statsmodels reference implementations
2. **Performance**: <100ms for 1M row tests
3. **Usability**: Clear interpretation of all test results
4. **Coverage**: Support for 90% of common statistical tests

---

## 10. Future Extensions

1. **Bayesian Statistics**: Bayesian hypothesis tests, credible intervals
2. **Causal Inference**: Propensity score matching, IV regression
3. **Survival Analysis**: Kaplan-Meier, Cox regression
4. **Spatial Statistics**: Geographic correlation, cluster detection

---

## 11. References

- [scipy.stats](https://docs.scipy.org/doc/scipy/reference/stats.html)
- [statsmodels](https://www.statsmodels.org/)
- [Statistical Tests Cheat Sheet](https://www.scribbr.com/statistics/statistical-tests/)
- [Effect Size Calculator](https://www.psychometrica.de/effect_size.html)
