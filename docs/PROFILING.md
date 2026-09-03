# Dataset profiling

`heldtospec profile` collects structural and descriptive statistics from one local
dataset.

```bash
heldtospec profile data/customers.parquet
```

## Options

| Option | Effect |
|---|---|
| `--minimal` | Skip type-specific analyzers, pattern detection, and generated warnings. |
| `--format console` | Render a Rich terminal report (default). |
| `--format json` | Emit the complete profile as JSON. |

Both modes report table row count, column count, estimated in-memory size, and
for every column its Polars dtype, null count/percentage, distinct count, and
first five values.

`distinct_count` is Polars' `n_unique()`, which **counts null as one of the
distinct values**. A column holding 1, 3, 5 and some nulls reports 4, not 3.
Subtract one when `null_count` is non-zero to get the number of distinct real
values. The warnings below already account for this: a column of one repeated
value and some nulls is flagged constant, and the candidate-key warning
requires no nulls at all.

Full mode additionally computes:

| Column kind | Statistics |
|---|---|
| Numeric | Minimum, maximum, mean, standard deviation, quartiles, median, zero count, and negative count. |
| String/categorical | Character-length range and mean, distinct count, five most common values, and counts matching built-in email, URL, UUID, IPv4, and US-phone patterns. |
| Date/datetime/time | Minimum, maximum, and range in days where applicable. |
| Boolean | True and false counts. |

The console view intentionally shows a compact subset. Use JSON when a caller
needs every collected field:

```bash
heldtospec profile data/customers.parquet --format json > profile.json
```

## Generated warnings

Full mode adds warnings for:

- empty tables;
- more than 5% or more than 50% nulls;
- completely null columns;
- constant non-empty columns;
- non-null columns whose values are all distinct;
- numeric distributions where the mean and median differ by more than the
  absolute mean; and
- numeric columns with more than 50% zero values.

Warnings are observations, not thresholds, and do not make a successful
profile command exit nonzero.

## Input formats

Profile mode uses the same local file-loader registry as a validation run.
Inspect the current installation with:

```bash
heldtospec plugins list --loaders
```

Some loaders require their optional dependency extra. Unsupported paths and
load errors return the data-error exit code.

## See also

- [Schema Inference](SCHEMA_INFERENCE.md)
- [Dataset Diff](DIFF.md)
