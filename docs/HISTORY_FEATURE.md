# History and Trend Comparison

HeldToSpec can store pipeline results in SQLite and compare numeric metrics in the
current run with their recent historical average.

## Store runs

```bash
heldtospec -c config.yaml --store-results
```

The default database is `.heldtospec/history.db`; select another path with
`--db-path`:

```bash
heldtospec -c config.yaml --store-results --db-path artifacts/history.db
```

The database stores one `runs` row per invocation and one `metric_results` row
per successfully evaluated metric. Execution-error records are represented by
the run status instead of being stored as metric values. Non-numeric values are
retained as strings; only numeric values participate in baseline comparison.

## Report against previous runs

```bash
heldtospec -c config.yaml --compare-to-baseline --baseline-runs 5
```

For each numeric metric with history, HeldToSpec logs the current value, the mean
of up to the requested number of previous matching values, and the percentage
change. The current run is not included in its own baseline. Comparison does
not store the current run unless `--store-results` is also supplied.

Reporting alone does not change the exit code. To make excessive deviation a
quality-gate failure, provide a percentage tolerance:

```bash
heldtospec -c config.yaml \
  --compare-to-baseline \
  --baseline-runs 10 \
  --baseline-tolerance 15
```

An absolute deviation greater than 15% adds a threshold violation and exits
with code 3. A metric without prior numeric values is skipped. A zero baseline
followed by another zero is a 0% change; a zero-to-nonzero transition is an
infinite relative change and therefore exceeds every finite tolerance.

## Common scheduled-run pattern

Use both flags so each run compares with history first and is then recorded:

```bash
heldtospec -c config.yaml \
  --compare-to-baseline \
  --baseline-tolerance 10 \
  --store-results
```

History comparison is separate from `heldtospec watch`: this feature uses the
SQLite store and a recent arithmetic mean, while watch mode learns baseline
files and supports z-score, IQR, and MAD detectors.

## See also

- [Anomaly Detection](ANOMALY_DETECTION.md)
- [CLI Reference](CLI.md#history-and-trends)
