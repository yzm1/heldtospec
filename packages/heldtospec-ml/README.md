# HeldToSpec ML

Machine-learning metrics for HeldToSpec.

## Installation

```bash
# From the repository root
pip install -e .
pip install -e packages/heldtospec-ml
```

## Metrics

- `pearson_r` calculates the Pearson correlation between each predictor and a
  target column.
- `linreg_r2` fits a scikit-learn linear regression to the predictors and
  returns its R² score on the supplied data.

Both metrics use the `correlation` scope:

```yaml
sources:
  - name: training_data
    files:
      - alias: training
        path: training.parquet

validate:
  - name: model_signal
    dataset: training_data
    scope: correlation
    scope_options:
      predictor_cols: [feature_a, feature_b]
      target_cols: [target]
    checks: [pearson_r, linreg_r2]
    thresholds:
      linreg_r2:
        min: 0.7
```

Installing the package registers its metrics through the `heldtospec.metrics`
entry-point group.
