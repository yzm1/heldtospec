# Schema Inference

`quivra infer` examines one local dataset and writes a runnable validation
configuration based on the values it observes.

```bash
# Print YAML to stdout
quivra infer data/orders.parquet

# Write it to a file
quivra infer data/orders.parquet -o orders-validation.yaml
```

The generated file already contains the input path. Review it before using it
as a long-lived contract: observed values are evidence, not necessarily the
full range of values the domain permits.

## Strictness

```bash
quivra infer data/orders.parquet --strictness strict -o strict.yaml
```

| Mode | Completeness for an observed non-null column | Numeric/string range | Candidate uniqueness |
|---|---|---|---|
| `strict` | Maximum 0% nulls | Observed bounds | Observed percentage (100% when fully unique) |
| `moderate` (default) | Maximum 1% nulls | 10% buffer around observed range | Minimum 99% |
| `relaxed` | No inferred null-percentage check | 20% buffer around observed range | Minimum 99% |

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
- `regex_match` when all sampled non-null strings match a recognized pattern;
  and
- `allowed_values` for low-cardinality columns.

Pattern inference recognizes UUID, ISO date/timestamp, email, integer-string,
and alphanumeric forms. Low-cardinality detection excludes fully unique small
samples so an identifier is not turned into a closed enum.

## Validate and run the result

```bash
quivra -c orders-validation.yaml --validate-config
quivra -c orders-validation.yaml
```

Inference reads through Quivra's local loader registry. Run
`quivra plugins list --loaders` to see formats available with the installed
extras.

## Data contracts

To generate the separate contract format instead of a validation config, use:

```bash
quivra contract init data/orders.parquet \
  --name orders \
  -o orders-contract.yaml
```

See [Data Contracts](CONTRACTS.md) for verification semantics.
