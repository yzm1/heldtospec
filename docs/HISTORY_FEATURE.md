# History & Trend Analysis

Quivra now supports persisting metric execution results to a local SQLite database and comparing current runs against historical baselines.

## Features

- **Local Persistence**: Save run metadata and metric results to `.quivra/history.db`.
- **Trend Analysis**: Compare current metric values against the average of the last N runs.
- **Drift Detection**: Logs percentage deviation from baseline.

## Usage

### 1. Store Results

To save the results of a run, add the `--store-results` flag:

```bash
quivra run config.yaml --store-results
```

This will:
- Create `.quivra/history.db` if it doesn't exist.
- Save a new record in the `runs` table.
- Save all metric results in the `metric_results` table.

### 2. Compare to Baseline

To check if the current run deviates from history, add `--compare-to-baseline`:

```bash
quivra run config.yaml --store-results --compare-to-baseline
```

Optional flags:
- `--baseline-runs N`: Use the last N runs to calculate the baseline (default: 5).
- `--db-path PATH`: Specify a custom location for the database.

## Schema

The SQLite database contains two tables:
- `runs`: `run_id`, `timestamp`, `status`, `config_hash`, etc.
- `metric_results`: `run_id`, `metric_name`, `value`, `scope`, etc.
