# Quivra Stats

Statistical distribution checks for Quivra, powered by SciPy.

## Installation

```bash
# From the repository root
pip install -e .
pip install -e packages/quivra-stats
```

## Metrics

- `ks_test` returns the two-sample Kolmogorov-Smirnov statistic and includes
  the p-value in result details.
- `population_stability_index` returns the Population Stability Index (PSI)
  between an actual/current column and an expected/reference column.

Both checks take two columns from a table-scoped slice:

```yaml
sources:
  - name: distributions
    files:
      - alias: samples
        path: samples.parquet

validate:
  - name: drift_checks
    dataset: distributions
    scope: table
    checks:
      - name: ks_test
        parameters:
          actual: current_value
          expected: baseline_value
      - name: population_stability_index
        parameters:
          actual: current_value
          expected: baseline_value
          buckets: 10
    thresholds:
      ks_test: {max: 0.1}
      population_stability_index: {max: 0.25}
```

Installing the package registers both names through the `quivra.metrics`
entry-point group.
