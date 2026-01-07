# Plan: Anomaly Detection Mode

## Overview

Instead of hardcoding thresholds ("completeness must be >= 95%"), anomaly detection learns what's "normal" from historical data and alerts when metrics deviate significantly.

This eliminates the most tedious part of data quality: figuring out what thresholds to set.

## Goals

1. Learn baseline metrics from N historical runs
2. Automatically detect statistically significant deviations
3. Support multiple detection algorithms (z-score, IQR, MAD, etc.)
4. Persist baselines for comparison across runs
5. Reduce false positives through tunable sensitivity

## Non-Goals

- Real-time streaming anomaly detection
- Root cause analysis (just detection)
- Automated remediation

## User Journey

```bash
# Step 1: Learn baseline from historical data
quivra watch learn --config config.yaml --runs 30
# Runs validation 30 times (or uses 30 historical result files)
# Stores baseline statistics

# Step 2: Monitor with anomaly detection
quivra watch run --config config.yaml
# Compares current metrics to baseline
# Alerts if anomalies detected

# Step 3: View baseline statistics
quivra watch status --config config.yaml
# Shows learned baselines for each metric
```

## Config Integration

```yaml
# config.yaml
datasets:
  - name: orders
    files:
      - path: data/orders_*.parquet

checks:
  - name: orders_quality
    dataset: orders
    scope: each_column
    default_metrics:
      - completeness
      - uniqueness
    
    # Instead of hardcoded thresholds:
    # thresholds:
    #   completeness:
    #     min: 0.95
    
    # Use anomaly detection:
    anomaly_detection:
      enabled: true
      sensitivity: medium  # low, medium, high
      algorithm: zscore    # zscore, iqr, mad
      min_samples: 10      # Minimum historical samples needed

# Global anomaly settings
anomaly:
  baseline_storage: .quivra/baselines/  # Where to store baselines
  lookback_window: 30  # Days of history to consider
  alert_on: deviation  # deviation, trend, both
```

## Detection Algorithms

### Z-Score (Default)
```
z = (current - mean) / stddev
anomaly if |z| > threshold
```
- Threshold: low=3, medium=2, high=1.5
- Works well for normally distributed metrics

### IQR (Interquartile Range)
```
anomaly if value < Q1 - k*IQR or value > Q3 + k*IQR
```
- k: low=3, medium=1.5, high=1.0
- Robust to outliers in baseline

### MAD (Median Absolute Deviation)
```
anomaly if |value - median| / MAD > threshold
```
- Most robust to non-normal distributions
- Good for metrics with occasional spikes

### Trend Detection (Optional)
- Detect gradual drift over time
- Linear regression on recent N values
- Alert if slope exceeds threshold

## Baseline Storage

```
.quivra/baselines/
├── orders_quality/
│   ├── completeness/
│   │   ├── customer_id.json
│   │   └── order_date.json
│   └── uniqueness/
│       └── order_id.json
└── manifest.json

# Example baseline file
{
  "metric": "completeness",
  "column": "customer_id",
  "samples": 30,
  "last_updated": "2026-01-04T12:00:00Z",
  "statistics": {
    "mean": 0.9823,
    "stddev": 0.0045,
    "median": 0.9830,
    "q1": 0.9795,
    "q3": 0.9856,
    "min": 0.9712,
    "max": 0.9901
  },
  "history": [
    {"timestamp": "2026-01-03", "value": 0.9823},
    {"timestamp": "2026-01-02", "value": 0.9815},
    ...
  ]
}
```

## Architecture

```
src/quivra/anomaly/
├── __init__.py
├── models.py          # Baseline, AnomalyResult models
├── detectors.py       # ZScoreDetector, IQRDetector, MADDetector
├── baseline.py        # BaselineStore - load/save/update baselines
├── learner.py         # Learn baselines from historical runs
├── monitor.py         # Compare current to baseline
└── cli.py             # watch learn, watch run, watch status
```

## Output Format

```json
{
  "status": "anomaly_detected",
  "timestamp": "2026-01-04T14:30:00Z",
  "anomalies": [
    {
      "check": "orders_quality",
      "metric": "completeness",
      "column": "customer_id",
      "current_value": 0.87,
      "expected_range": [0.97, 0.99],
      "baseline_mean": 0.98,
      "deviation": -5.2,  // z-score
      "severity": "high",
      "message": "completeness for customer_id is 5.2 standard deviations below normal"
    }
  ],
  "passed": [
    // Metrics that were within expected range
  ]
}
```

## Sensitivity Levels

| Level | Z-Score Threshold | Description |
|-------|------------------|-------------|
| Low | 3.0 | Only extreme outliers (99.7% CI) |
| Medium | 2.0 | Significant deviations (95% CI) |
| High | 1.5 | Sensitive to smaller changes |

## Cold Start Problem

When there's no baseline:
1. First N runs: Collect metrics without alerting
2. After N runs: Start anomaly detection
3. User can bootstrap with: `quivra watch learn --from-results results/*.json`

## Implementation Phases

### Phase 1: Baseline Infrastructure (Must)
- BaselineStore for persisting/loading baselines
- Baseline data model
- CLI: `quivra watch status`

### Phase 2: Learning Mode (Must)
- Collect metrics from multiple runs
- Calculate baseline statistics
- CLI: `quivra watch learn`

### Phase 3: Detection Algorithms (Must)
- Z-score detector
- IQR detector
- MAD detector
- Configurable sensitivity

### Phase 4: Monitoring Mode (Must)
- Compare current metrics to baseline
- Generate anomaly reports
- CLI: `quivra watch run`

### Phase 5: Trend Detection (Should)
- Detect gradual drift
- Rolling window analysis
- Slope-based alerts

### Phase 6: Baseline Management (Should)
- Expire old samples
- Manual baseline adjustment
- Baseline export/import

### Phase 7: Advanced (Could)
- Seasonal baselines (day of week, time of day)
- Per-partition baselines
- Correlation anomalies (two metrics usually move together)

## Success Metrics

- Zero-config anomaly detection works out of the box
- False positive rate < 5% with medium sensitivity
- Detection latency < 1s after validation completes

## Open Questions

1. Where to store baselines?
   - **Decision**: Local `.quivra/` directory by default, configurable to S3/GCS

2. How to handle schema changes?
   - **Decision**: Reset baseline for affected columns, warn user

3. Should anomaly detection be default?
   - **Decision**: No, opt-in. Thresholds still work for deterministic checks.

## References

- [Netflix Anomaly Detection](https://netflixtechblog.com/rad-outlier-detection-on-big-data-d6b0494371cc)
- [Uber's Argos](https://eng.uber.com/argos-real-time-alerts/)
- [Great Expectations Profiler](https://docs.greatexpectations.io/docs/guides/expectations/how_to_create_and_edit_expectations_with_a_profiler/)
