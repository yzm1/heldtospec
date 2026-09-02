# HeldToSpec Stats

Direct-import compatibility for HeldToSpec's SciPy-powered statistical checks.

## Installation

```bash
# From the repository root
pip install -e .
pip install -e packages/heldtospec-stats
```

## Compatibility contract

HeldToSpec core owns and registers the configured metric names. This package keeps
the historical Python classes importable for applications that instantiated
them directly:

```python
from heldtospec_stats import KSTest, PopulationStabilityIndex
```

The equivalent configured checks use core's maintained implementations:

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

Current HeldToSpec core releases register both configured metric names. This
package retains the `KSTest` and `PopulationStabilityIndex` classes for direct
import compatibility, but does not register duplicate implementations that
would replace the maintained core metrics during discovery.
