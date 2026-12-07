# 22. dbt integration strategy

Date: 2026-01-04

## Status

Accepted (direction amended and implemented 2026-08-25)

## Context

HeldToSpec and dbt overlap on a small set of column assertions. Teams that author
checks in HeldToSpec may need equivalent dbt tests in a model's `schema.yml`, but
most HeldToSpec metrics have no dbt analogue.

The original proposal described importing dbt manifests and running HeldToSpec as
a dbt-project executor. The team did not implement that direction because it would couple
HeldToSpec to dbt artifact versions and warehouse resolution. The smaller,
deterministic integration is export from a resolved HeldToSpec configuration.

## Decision

Provide a one-way `export-dbt` command:

```bash
heldtospec export-dbt \
  --config heldtospec.yaml \
  --output schema.yml \
  --dbt-version 2
```

`--source <name>` limits the exported analysis tasks to one HeldToSpec data source.
Schema versions 1 and 2 are accepted.

### Mapping

Only column metrics under `column_metrics` are exportable. Current mappings
are:

| HeldToSpec metric | dbt test |
|---|---|
| `column_null_percentage` | `not_null` |
| `column_uniqueness_percentage` | `unique` |
| `unique_key_check` | `unique` |
| `primary_key_valid` | `unique` |
| `allowed_values` | `accepted_values` |
| `enum_check` | `accepted_values` |

For accepted-value checks, HeldToSpec's `allowed_values` parameter becomes dbt's
`values` list. Percentage-based HeldToSpec metrics map approximately to dbt's
absolute assertions; a non-default HeldToSpec threshold cannot be represented in
the generated built-in dbt test.

Metrics without an equivalent are logged as unmapped and omitted. An export
that produces no dbt models fails rather than writing an apparently successful
empty schema.

### Boundary

The `export-dbt` command does not:

- parse `manifest.json` or `run_results.json`;
- discover model storage paths from a dbt project;
- run as a dbt adapter or dbt Cloud integration; or
- provide `heldtospec dbt import` or `--dbt-project` commands.

Note (0.4.0): a separate Python API, `heldtospec.contracts.prove.dbt`, does read
`manifest.json`, run `dbt test` over generated seeds and read `run_results.json`
back, to grade whether a dbt project's tests would catch a violation.
[Contract prove](../CONTRACT_PROVE.md#grading-a-dbt-project) documents it. It
does not change the export boundary above.

dbt runs and HeldToSpec runs remain separately scheduled. The generated YAML is a
portability aid for the assertions both systems can express.

## Consequences

### Positive

- No dbt runtime dependency or manifest compatibility matrix.
- Generated YAML uses real registered HeldToSpec metric names and valid dbt test
  names.
- Unmappable checks remain observable instead of silently disappearing.

### Negative

- The integration is one-way.
- Table, distribution, temporal, cross-source, and non-default percentage
  semantics do not round-trip to dbt built-ins.
- Users must associate the exported model names with their dbt project.

## Verification

Tests cover schema versions 1 and 2, source filtering, every mapping,
unmappable metrics, invalid configuration, empty exports, and successful CLI
file creation.

## References

- [CLI reference](../CLI.md)
- [dbt data tests](https://docs.getdbt.com/docs/build/data-tests)
