# Schema inference

`heldtospec infer` examines one local dataset and writes a runnable validation
configuration based on the values it observes.

```bash
# Print YAML to stdout
heldtospec infer data/orders.parquet

# Write it to a file
heldtospec infer data/orders.parquet -o orders-validation.yaml
```

The generated file already contains the input path. Review it before using it
as a long-lived contract: observed values are evidence, not necessarily the
full range of values the domain permits.

## Strictness

```bash
heldtospec infer data/orders.parquet --strictness strict -o strict.yaml
```

| Mode | Completeness for an observed non-null column | Numeric/string range | Candidate uniqueness |
|---|---|---|---|
| `strict` | Maximum 0% nulls | Observed bounds | Observed percentage (100% when fully unique) |
| `moderate` (default) | Maximum 1% nulls | 10% buffer around observed range | Minimum 99% when fully unique, otherwise the observed percentage |
| `relaxed` | No inferred null-percentage check | 20% buffer around observed range | Minimum 99% when fully unique, otherwise the observed percentage |

For integer columns, buffered numeric bounds are converted to integers.
Pattern and allowed-value checks remain exact in all three modes, so remove or
broaden them when the sample does not contain the whole domain.

## Generated tasks

Depending on the observed columns, the output can contain:

- one table-level `schema_match` check using the exact source Polars dtypes;
- `column_null_percentage` checks for columns observed without nulls;
- `column_uniqueness_percentage` for columns more than 99% unique;
- `range_check` for numeric columns;
- `string_length_range` for strings;
- `regex_match` when at least 99.9% of sampled non-null strings match a
  recognized pattern (the generated check requires 100%, so remove it if the
  sample itself has non-matching values); and
- `allowed_values` for low-cardinality columns.

Pattern inference recognizes UUID, ISO date/timestamp, email, integer-string,
and alphanumeric forms. Low-cardinality detection excludes fully unique small
samples so inference does not turn an identifier into a closed enum.

### What inference does not check: row count

There is no `row_count` check in the generated config, and that is deliberate.
Every check above is a statement about *values* that one observation can
support. Expected **volume** is not: a table seen once with 200 rows tells you
nothing about whether 5 rows tomorrow is a broken upstream job or a quiet
Sunday, and a bound guessed from a single sample produces false alarms on the
first legitimate change.

The consequence is worth knowing before you rely on an inferred config: a
table that loses most of its rows still passes, so long as the rows remaining
look like the ones observed.

Two ways to cover it:

- Add a threshold yourself, if you know the range:

  ```yaml
  checks: [row_count]
  thresholds:
    row_count: {min: 1000}
  ```

- Or learn it from history with [`heldtospec watch`](ANOMALY_DETECTION.md), which
  is built for exactly the question a single sample cannot answer: it records
  the values recorded by past runs and flags departures from that history.

## Validate and run the result

```bash
heldtospec -c orders-validation.yaml --validate-config
heldtospec -c orders-validation.yaml
```

Inference reads through HeldToSpec's local loader registry. Run
`heldtospec plugins list --loaders` to see formats available with the installed
extras.

## Data contracts

To generate the separate contract format instead of a validation config, use:

```bash
heldtospec contract init data/orders.parquet \
  --name orders \
  -o orders-contract.yaml
```

See [Data Contracts](CONTRACTS.md) for verification semantics.
