# Anomaly Detection

Quivra's Anomaly Detection ("Watch Mode") allows you to automatically detect data quality issues without hardcoding thresholds. It learns from historical execution data to establish a baseline of "normal" behavior for your metrics and alerts you when new data deviates significantly.

## Workflow

The typical workflow involves three steps:
1. **Learn**: Build baselines from historical run data.
2. **Run**: Execute the pipeline and check for anomalies against the baseline.
3. **Status**: Inspect the learned baselines.

### 1. Learning Baselines

To start, you need historical data. Quivra uses the JSON output from previous runs to learn what is normal.

```bash
# 1. Run your pipeline and save results (do this multiple times/days)
quivra -c config.yaml --format json --out history/run_2023_01_01.json
quivra -c config.yaml --format json --out history/run_2023_01_02.json
...

# 2. Learn from this history
quivra watch learn --history-dir history/ --min-samples 5
```

This will calculate statistics (Mean, StdDev, Median, MAD, etc.) for every metric found in the history files and store them in `.quivra/baselines/`.

### 2. Detecting Anomalies

Once baselines are learned, you can run the pipeline in "watch mode". This executes the checks defined in your config and compares the results against the stored baselines.

```bash
quivra watch run -c config.yaml
```

Options:
- `--sensitivity`: `low`, `medium` (default), `high`. Controls how strict the detection is.
- `--algorithm`: `zscore` (default), `iqr`, `mad`. Choose the statistical method.

If an anomaly is detected, the command will exit with a non-zero status code and print a report:

```text
Detected 1 anomalies:
Metric                                             | Value      | Expected             | Severity
----------------------------------------------------------------------------------------------------
orders::row_count                                  | 50.00      | [90.00, 110.00]      | high    
```

### 3. Checking Status

You can view the currently stored baselines to understand what Quivra considers "normal".

```bash
quivra watch status
```

Output:
```text
Metric                                             | Samples  | Mean       | StdDev     | Median    
----------------------------------------------------------------------------------------------------
orders::row_count                                  | 30       | 100.00     | 5.00       | 100.00    
orders::completeness:customer_id                   | 30       | 1.00       | 0.00       | 1.00      
```

## Algorithms

### Z-Score (Standard Score)
*Best for: Normally distributed data (bell curve).*
Calculates how many standard deviations a value is from the mean.
- **Low Sensitivity**: Threshold = 3 sigma
- **Medium Sensitivity**: Threshold = 2 sigma
- **High Sensitivity**: Threshold = 1.5 sigma

### IQR (Interquartile Range)
*Best for: Data with outliers in the baseline.*
Uses the range between the 25th and 75th percentile.
- Anomaly if value is outside `[Q1 - k*IQR, Q3 + k*IQR]`
- **Low Sensitivity**: k = 3.0
- **Medium Sensitivity**: k = 1.5
- **High Sensitivity**: k = 1.0

### MAD (Median Absolute Deviation)
*Best for: Robust detection, non-normal distributions.*
Uses the median of absolute deviations from the median.
- **Low Sensitivity**: Threshold = 3.5
- **Medium Sensitivity**: Threshold = 2.5
- **High Sensitivity**: Threshold = 2.0

## Configuration

Currently, anomaly detection settings are global flags passed to the CLI. Future versions will support per-check configuration in `config.yaml`.
