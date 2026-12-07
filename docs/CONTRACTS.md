# Data contracts

A HeldToSpec contract records dataset ownership, consumers, schema declarations,
column constraints, and selected service-level checks in a standalone YAML
file.

## Create a contract

Generate a starting contract from a local dataset:

```bash
heldtospec contract init data/orders.parquet \
  --name orders \
  --output contracts/orders.yaml
```

The generated schema is a starting point; review nullability, uniqueness,
constraints, ownership, and SLAs before publishing it.

## Contract structure

```yaml
contract:
  name: orders
  version: 1.0.0
  owner:
    team: checkout
    slack: "#checkout-data"
  consumers:
    - team: finance
      use_case: revenue reporting
  schema:
    columns:
      - name: order_id
        type: Int64
        nullable: false
        unique: true
      - name: amount
        type: Float64
        nullable: false
        constraints:
          min: 0
      - name: status
        type: String
        allowed_values: [pending, paid, failed]
  sla:
    freshness:
      max_age: 24h
      timestamp_column: created_at
    completeness:
      min_rows: 100
      max_null_percentage: 0.01
  checks:
    - name: nonnegative_amount
      expr: amount >= 0
```

`max_null_percentage` is a fraction: `0.01` means one percent. Duration units
for `max_age` are `s`, `m`, `h`, and `d`.

## Validate contract syntax

```bash
heldtospec contract lint contracts/orders.yaml
```

Linting validates the contract model and rejects unknown or misspelled keys.
It does not load the dataset.

## Verify a dataset

```bash
heldtospec contract verify contracts/orders.yaml data/orders.parquet
```

Verification maps the following declarations to executable HeldToSpec checks:

| Declaration | Enforced check |
|---|---|
| `schema.columns[].name` / `.type` | Every declared column must exist with the declared Polars dtype. |
| `nullable: false` | Null percentage must be zero for that column. |
| `unique: true` | Uniqueness percentage must be 100 for that column. |
| `allowed_values` | Count outside the allowed set must be zero. |
| `constraints.min` / `.max` | Count outside the numeric range must be zero. |
| `constraints.regex` | Regex-match percentage must be 100. |
| `references` | Every value must exist in the parent column (`referential_integrity`). Compiled only when the parent table is passed with `--reference ALIAS=PATH`. |
| `sla.freshness` | `freshness_check` must pass for the timestamp column. |
| `sla.completeness.min_rows` | Row count must meet the minimum. |
| `sla.completeness.max_null_percentage` | Every declared column must meet the null limit. |
| `checks[].expr` | The expression must be true for every row. |

Ownership, consumers, and descriptions are contract metadata in the current
verifier. A bare `checks[].metric` has no pass condition; use `expr` or a
concrete column constraint for a check that must gate the run.

`verify` checks a foreign key such as `references: customers.id` against the
parent table you name with `--reference`:

```bash
heldtospec contract verify contracts/orders.yaml data/orders.parquet \
  --reference customers=data/customers.parquet
```

`verify` prints every promise that compiles to no check as undefended: a
foreign key with no `--reference` for its parent, a bare `checks[].metric`, or
`sla.quality.min_validity`. To silence one, record your reason under
`accepted`: `accepted: {<clause>: <reason>}` on a column or on `sla` (for
example `accepted: {references: <reason>}`), and `accepted: <reason>` on a
check. Pass `--strict` to make `verify` exit `1` while any undefended promise
remains.

The verification command returns the underlying pipeline exit code, including
code 3 for a constraint violation. It fails rather than reporting success if
the contract produces no executable checks.

A failed verification names the columns that broke the contract and the rule
each one broke, so a drift can be read off the panel rather than out of the
logs.

### What a contract does and does not reject

A contract is **additive-compatible**: a column that appears in the data but
not in the contract passes. Removing a column, renaming one (which reads as a
removal plus an addition), changing a column's type, introducing a null in a
`nullable: false` column, or introducing a duplicate in a `unique: true`
column all fail.

There is currently **no way to write a closed contract** -- one that rejects an
unexpected column. The `no_extra_columns` metric exists, but a `checks:` entry
takes only `name`, `expr`, `metric` and `accepted`, with no `parameters:` or
`thresholds:`, so the metric cannot be given its `allowed_columns` list or a
bound to fail on. If an unexpected column matters for your data -- an upstream
schema change, or a field appearing where it should not -- verify it outside
the contract for now.

## Check that the contract catches violations

Run `heldtospec contract prove` to see which clauses catch generated boundary
violations. The report also identifies clauses the command could not grade.
See [Contract proof](CONTRACT_PROVE.md) for verdicts, CI usage, and limits.

## Generate documentation

Render a contract for a catalog or wiki:

```bash
heldtospec contract docs contracts/orders.yaml --output orders-contract.md
```

Omit `--output` to write Markdown to stdout.

## See also

- [CLI Reference](CLI.md#subcommands)
- [Configuration Reference](CONFIG_REFERENCE.md)
