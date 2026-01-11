# Quivra ML

Machine Learning metrics for Quivra.

## Installation

```bash
pip install quivra-ml
```

Or via main package:

```bash
pip install quivra[ml]
```

## Available Metrics

### Regression

*   **`pearson_r`**: Calculates Pearson correlation coefficient between a target column and one or more predictors.
*   **`linreg_r2`**: (Requires `scikit-learn`) Calculates the R² score of an OLS linear regression model fitted on the provided features and target.

## Usage

Metrics are automatically registered when the package is installed.

```yaml
metrics:
  - type: pearson_r
    params: ...
```
