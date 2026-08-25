# 22. dbt Integration Strategy

Date: 2026-01-04

## Status

Accepted (direction amended and implemented 2026-08-25)

## Context

Quivra and dbt overlap on a small set of column assertions. Teams that author
checks in Quivra may need equivalent dbt tests in a model's `schema.yml`, but
most Quivra metrics have no dbt analogue.

The original proposal described importing dbt manifests and running Quivra as
a dbt-project executor. That direction was not implemented and would couple
Quivra to dbt artifact versions and warehouse resolution. The smaller,
deterministic integration is export from a resolved Quivra configuration.

## Decision

Provide a one-way `export-dbt` command:

```bash
quivra export-dbt \
  --config quivra.yaml \
  --output schema.yml \
  --dbt-version 2
```

`--source <name>` limits the exported analysis tasks to one Quivra data source.
Schema versions 1 and 2 are accepted.

### Mapping

Only column metrics under `column_metrics` are exportable. Current mappings
are:

| Quivra metric | dbt test |
|---|---|
| `column_null_percentage` | `not_null` |
| `column_uniqueness_percentage` | `unique` |
| `unique_key_check` | `unique` |
| `primary_key_valid` | `unique` |
| `allowed_values` | `accepted_values` |
| `enum_check` | `accepted_values` |

For accepted-value checks, Quivra's `allowed_values` parameter becomes dbt's
`values` list. Percentage-based Quivra metrics map approximately to dbt's
absolute assertions; a non-default Quivra threshold cannot be represented in
the generated built-in dbt test.

Metrics without an equivalent are logged as unmapped and omitted. An export
that produces no dbt models fails rather than writing an apparently successful
empty schema.

### Boundary

Quivra does not currently:

- parse `manifest.json` or `run_results.json`;
- discover model storage paths from a dbt project;
- run as a dbt adapter or dbt Cloud integration; or
- provide `quivra dbt import` or `--dbt-project` commands.

dbt runs and Quivra runs remain separately scheduled. The generated YAML is a
portability aid for the assertions both systems can express.

## Consequences

### Positive

- No dbt runtime dependency or manifest compatibility matrix.
- Generated YAML uses real registered Quivra metric names and valid dbt test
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
