# ML Metrics Package Plan

**Task ID**: 12.1  
**Status**: Planning  
**Author**: A1  
**Created**: 2026-01-09  
**Complexity**: Medium-High  

---

## 1. Overview

### 1.1 Problem Statement

Machine learning workflows require specialized validation metrics that go beyond traditional data quality checks. Users need to validate:

- Model input/output data characteristics
- Feature distributions and drift
- Prediction quality and consistency
- Training vs inference data alignment

### 1.2 Proposed Solution

Create an optional ML metrics package (`quivra[ml]`) that provides specialized validation checks for machine learning pipelines.

```bash
# Installation
pip install quivra[ml]
```

### 1.3 Goals

1. **Feature Quality**: Validate ML feature distributions and characteristics
2. **Model Monitoring**: Detect prediction drift and anomalies
3. **Data Drift**: Compare training vs production data distributions
4. **Integration**: Work seamlessly with existing Quivra workflows

---

## 2. Metrics Catalog

### 2.1 Feature Validation Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `feature_mean_drift` | Compare feature mean to baseline | Z-score |
| `feature_variance_drift` | Compare feature variance to baseline | Ratio |
| `feature_distribution_shift` | KS-test for distribution change | p-value |
| `feature_outlier_rate` | Percentage of outliers (IQR method) | Percentage |
| `feature_correlation_stability` | Compare feature correlations | Max delta |
| `feature_importance_check` | Verify important features are non-null | Pass/fail |
| `categorical_frequency_shift` | Chi-square test for category drift | p-value |

### 2.2 Prediction Validation Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `prediction_range_check` | Verify predictions in expected range | Pass/fail |
| `prediction_distribution` | Check prediction distribution shape | Statistics |
| `prediction_confidence_stats` | Analyze confidence/probability distributions | Mean, std |
| `class_balance_check` | Verify predicted class proportions | Chi-square |
| `prediction_anomaly_rate` | Detect unusual prediction patterns | Percentage |

### 2.3 Model Comparison Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `prediction_agreement` | Compare two model predictions | Agreement % |
| `prediction_correlation` | Pearson correlation of predictions | Correlation |
| `label_consistency` | Check ground truth consistency | Conflict rate |
| `ensemble_variance` | Measure prediction variance across models | Variance |

### 2.4 Training Data Metrics

| Metric Name | Description | Output |
|-------------|-------------|--------|
| `class_imbalance_ratio` | Ratio of majority/minority classes | Ratio |
| `target_distribution` | Describe target variable distribution | Statistics |
| `feature_target_correlation` | Correlation between features and target | Matrix |
| `sample_weight_check` | Validate sample weights if present | Statistics |

---

## 3. Technical Design

### 3.1 Package Structure

```
src/quivra/ml/
├── __init__.py              # Public API, metric registration
├── base.py                  # Base classes and protocols
├── feature_metrics.py       # Feature validation metrics
├── prediction_metrics.py    # Prediction validation metrics
├── drift_metrics.py         # Distribution drift detection
├── comparison_metrics.py    # Model comparison metrics
├── training_metrics.py      # Training data quality
└── utils.py                 # Statistical utilities
```

### 3.2 Dependencies

```toml
# pyproject.toml
[project.optional-dependencies]
ml = [
    "scipy>=1.10.0",      # Statistical tests
    "scikit-learn>=1.3",  # Imputation, preprocessing
]
```

### 3.3 Core API

```python
# src/quivra/ml/__init__.py

from quivra.registry import register

# Feature metrics
@register("feature_mean_drift")
def feature_mean_drift(
    data: pl.DataFrame,
    column: str,
    baseline_mean: float,
    baseline_std: float,
) -> float:
    """
    Calculate Z-score of current mean vs baseline.
    
    Args:
        data: DataFrame to analyze
        column: Column name
        baseline_mean: Expected mean from training
        baseline_std: Expected std from training
        
    Returns:
        Z-score indicating drift magnitude
    """
    current_mean = data[column].mean()
    z_score = abs(current_mean - baseline_mean) / baseline_std
    return z_score


@register("feature_distribution_shift")
def feature_distribution_shift(
    data: pl.DataFrame,
    column: str,
    reference_sample: list[float],
) -> float:
    """
    Kolmogorov-Smirnov test for distribution shift.
    
    Returns:
        p-value (lower = more drift)
    """
    from scipy import stats
    
    current = data[column].drop_nulls().to_list()
    stat, pvalue = stats.ks_2samp(current, reference_sample)
    return pvalue
```

### 3.4 Configuration Example

```yaml
# ML feature validation config
sources:
  - name: model_inputs
    files:
      - alias: features
        path: production_features.parquet

validate:
  - task_name: feature_quality
    dataset: model_inputs
    scope: each_column
    columns: [age, income, credit_score, employment_years]
    checks:
      - feature_mean_drift
      - feature_outlier_rate
    params:
      feature_mean_drift:
        # Baselines from training data
        baseline_mean:
          age: 35.2
          income: 52000
          credit_score: 680
          employment_years: 8.5
        baseline_std:
          age: 12.1
          income: 28000
          credit_score: 95
          employment_years: 6.2
    thresholds:
      feature_mean_drift:
        max: 2.0  # Alert if Z-score > 2
      feature_outlier_rate:
        max: 5.0  # Max 5% outliers

  - task_name: prediction_quality
    dataset: model_inputs
    scope: full_table
    checks:
      - prediction_range_check
      - class_balance_check
    params:
      prediction_range_check:
        column: predicted_probability
        min: 0.0
        max: 1.0
      class_balance_check:
        column: predicted_class
        expected_proportions:
          approved: 0.7
          denied: 0.3
        tolerance: 0.1  # Allow 10% deviation
```

---

## 4. Implementation Plan

### Phase 1: Core Infrastructure (Week 1)

1. Create package structure
2. Add optional dependencies to pyproject.toml
3. Implement base metric registration
4. Write unit test framework

### Phase 2: Feature Metrics (Week 2)

1. Implement `feature_mean_drift`
2. Implement `feature_variance_drift`
3. Implement `feature_outlier_rate`
4. Implement `feature_distribution_shift`

### Phase 3: Prediction Metrics (Week 3)

1. Implement `prediction_range_check`
2. Implement `prediction_distribution`
3. Implement `class_balance_check`
4. Implement `prediction_anomaly_rate`

### Phase 4: Drift Detection (Week 4)

1. Implement `categorical_frequency_shift`
2. Implement `feature_correlation_stability`
3. Add baseline management utilities
4. Document drift detection workflows

### Phase 5: Documentation & Examples (Week 5)

1. Write user guide: `docs/ML_METRICS.md`
2. Create examples: `examples/ml/`
3. Add integration tests
4. Performance benchmarks

---

## 5. Use Cases

### 5.1 Production Model Monitoring

Monitor ML model inputs and outputs in production:

```yaml
validate:
  - task_name: production_monitoring
    dataset: inference_logs
    scope: full_table
    checks:
      - feature_distribution_shift
      - prediction_confidence_stats
      - prediction_anomaly_rate
    thresholds:
      feature_distribution_shift:
        min: 0.05  # p-value threshold (KS-test)
      prediction_anomaly_rate:
        max: 1.0  # Max 1% anomalous predictions
```

### 5.2 Training Data Quality

Validate training data before model training:

```yaml
validate:
  - task_name: training_data_quality
    dataset: training_set
    scope: each_column
    checks:
      - column_null_percentage
      - feature_outlier_rate
      - class_imbalance_ratio
    columns: [feature_1, feature_2, feature_3, target]
    thresholds:
      column_null_percentage:
        max: 5.0
      class_imbalance_ratio:
        max: 10.0  # No more than 10:1 imbalance
```

### 5.3 A/B Test Validation

Compare predictions between model versions:

```yaml
validate:
  - task_name: model_comparison
    dataset: ab_test_results
    scope: full_table
    checks:
      - prediction_agreement
      - prediction_correlation
    params:
      prediction_agreement:
        column_a: model_v1_prediction
        column_b: model_v2_prediction
      prediction_correlation:
        column_a: model_v1_score
        column_b: model_v2_score
    thresholds:
      prediction_agreement:
        min: 95.0  # At least 95% agreement
```

---

## 6. Baseline Management

### 6.1 Baseline Storage

ML metrics often need reference data (training statistics, sample distributions). Options:

1. **Inline in YAML**: Simple but verbose
2. **External JSON/YAML**: Reference file with baselines
3. **Baseline commands**: `quivra baseline learn` / `quivra baseline apply`

### 6.2 Proposed CLI

```bash
# Learn baselines from training data
quivra baseline learn \
    --data training.parquet \
    --metrics feature_mean_drift,feature_distribution_shift \
    --output baselines.json

# Apply baselines in validation
quivra run -c config.yaml --baselines baselines.json
```

### 6.3 Baseline File Format

```json
{
  "created_at": "2026-01-09T10:30:00Z",
  "source": "training.parquet",
  "features": {
    "age": {
      "mean": 35.2,
      "std": 12.1,
      "min": 18,
      "max": 85,
      "sample": [22, 35, 41, 28, 55, 33, 47, 29, 38, 42]
    },
    "income": {
      "mean": 52000,
      "std": 28000,
      "min": 15000,
      "max": 250000,
      "sample": [45000, 62000, 38000, 75000, 52000]
    }
  }
}
```

---

## 7. Statistical Considerations

### 7.1 Sample Size Requirements

| Test | Minimum Samples | Recommended |
|------|-----------------|-------------|
| KS Test | 50 | 200+ |
| Chi-Square | 5 per category | 20+ per category |
| Z-Score | 30 | 100+ |
| Correlation | 30 | 100+ |

### 7.2 Multiple Testing Correction

When running many drift tests, apply Bonferroni or FDR correction:

```yaml
params:
  feature_distribution_shift:
    correction: "bonferroni"  # or "fdr"
    alpha: 0.05
```

### 7.3 Confidence Intervals

Report confidence intervals for statistics:

```yaml
params:
  feature_mean_drift:
    confidence_level: 0.95
    report_ci: true
```

---

## 8. Integration Points

### 8.1 MLflow

```python
# Log Quivra results to MLflow
import mlflow
from quivra import validate

results = validate("config.yaml")
mlflow.log_metrics({
    r["metric"]: r["value"] 
    for r in results 
    if isinstance(r["value"], (int, float))
})
```

### 8.2 Evidently AI

Complement Evidently reports with Quivra validation:

```yaml
# Use Evidently for visualization, Quivra for CI/CD gates
validate:
  - task_name: evidently_gate
    checks:
      - feature_distribution_shift
    thresholds:
      feature_distribution_shift:
        min: 0.01  # Block deploy if p-value < 0.01
```

### 8.3 Feature Stores

Validate features from Feast, Tecton, etc.:

```yaml
sources:
  - name: feast_features
    type: feast
    feature_view: user_features
    entity_df: entities.parquet
```

---

## 9. Testing Strategy

### 9.1 Unit Tests

- Test each metric with known distributions
- Verify statistical tests match scipy reference implementations
- Edge cases: empty data, single value, all nulls

### 9.2 Integration Tests

- End-to-end ML pipeline validation
- Baseline learn → apply workflow
- Multi-metric configurations

### 9.3 Property-Based Tests

- Use Hypothesis to generate random distributions
- Verify metrics detect synthetic drift
- Verify no false positives on identical data

---

## 10. Success Metrics

1. **Adoption**: 20% of Quivra users install `quivra[ml]`
2. **Detection**: Correctly identify 95%+ of synthetic drifts
3. **Performance**: <1s for 1M row drift detection
4. **Usability**: Clear documentation, examples for common ML use cases

---

## 11. Future Extensions

1. **Deep Learning Metrics**: Layer activation statistics, gradient checks
2. **NLP Metrics**: Embedding drift, vocabulary coverage
3. **Time Series**: Seasonality detection, trend analysis
4. **AutoML Integration**: Hyperparameter validation, search space checks

---

## 12. References

- [Evidently AI](https://evidentlyai.com/) - ML monitoring concepts
- [Whylogs](https://whylabs.ai/whylogs) - Data logging for ML
- [Great Expectations ML](https://docs.greatexpectations.io/) - Competitor reference
- [scipy.stats](https://docs.scipy.org/doc/scipy/reference/stats.html) - Statistical tests
