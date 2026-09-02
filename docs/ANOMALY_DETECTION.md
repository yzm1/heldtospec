# Anomaly Detection

`heldtospec watch` learns per-metric baseline files from prior JSON results and
checks a new pipeline run with z-score, IQR, or MAD detection.

## 1. Collect JSON results

Each input file must contain the JSON list emitted by HeldToSpec. Collect several
runs in one directory:

```bash
mkdir -p history
heldtospec -c config.yaml --format json --out history/run-01.json
heldtospec -c config.yaml --format json --out history/run-02.json
```

Only records with `dataset`, `task_name`, `metric`, and a numeric `value` can
form a baseline.

## 2. Learn baselines

```bash
heldtospec watch learn --history-dir history --min-samples 2
```

`--min-samples` here is the minimum for *learning* a baseline. Detection has
its own minimum, `min_samples`, which defaults to **10**: `watch run` skips
any metric whose baseline holds fewer samples than that, and says so rather
than reporting a clean result. Learning from two runs and detecting with the
default therefore checks nothing -- record at least ten runs, or lower
`min_samples` in the task's `anomaly_detection` settings to match the history
you have.

HeldToSpec aggregates matching metric identities, calculates their descriptive
statistics, and writes baseline JSON under `.heldtospec/baselines/`. Use a larger
sample history for meaningful production thresholds. The command
fails if the directory is missing, contains no JSON files, or yields no metric
with enough usable samples.

Inspect the learned identities and statistics with:

```bash
heldtospec watch status
```

## 3. Detect anomalies

```bash
heldtospec watch run -c config.yaml --algorithm zscore --sensitivity medium
```

The supported algorithms are `zscore`, `iqr`, and `mad`; sensitivity is
`low`, `medium`, or `high`. The command runs the pipeline first. Pipeline
errors retain their normal exit code, detected anomalies exit nonzero, and a
run with no detected anomalies exits zero.

Metrics that have no learned baseline, are non-numeric, or have fewer than the
effective `min_samples` observations are skipped.

## Per-task configuration

An analysis task can override the command defaults or opt out:

```yaml
validate:
  - name: orders_quality
    dataset: orders
    scope: table
    checks: [row_count]
    anomaly_detection:
      enabled: true
      algorithm: iqr
      sensitivity: high
      min_samples: 20
```

When present and enabled, the task block takes precedence over
`--algorithm` and `--sensitivity`. Setting `enabled: false` excludes that task
from watch detection.

## Detector thresholds

| Detector | Low sensitivity | Medium sensitivity | High sensitivity |
|---|---:|---:|---:|
| z-score | 3 standard deviations | 2 standard deviations | 1.5 standard deviations |
| IQR | `3.0 × IQR` fences | `1.5 × IQR` fences | `1.0 × IQR` fences |
| MAD | median-deviation ratio 3.5 | ratio 2.5 | ratio 2.0 |

A value different from a constant baseline is treated as anomalous by all
three detectors.

## See also

- [History and Trend Comparison](HISTORY_FEATURE.md)
- [CLI Reference](CLI.md)
