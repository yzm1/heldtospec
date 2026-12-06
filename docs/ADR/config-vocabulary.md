# ADR: unify configuration vocabulary

**Status**: Accepted
**Date**: 2024-05-23
**Author**: maintainer

## Context

The current configuration vocabulary has evolved organically and contains some verbose or technical terms that may not be intuitive for new users.
- `data_sources` is verbose.
- `analysis_tasks` is technical and doesn't convey the intent of "validation".
- `default_metrics` is implementation-specific (metrics applied by default vs column_metrics).
- The project recently aliased `view` to `scope`, but the new structure should use `scope`.

We want a cleaner, more "declarative" syntax that reads like a specification of what to validate.

## Decision

We will rename the top-level sections and key fields in the configuration YAML to be more concise and intent-driven.

### 1. Top-level sections

- Rename `data_sources` -> `sources`.
  - Rationale: Shorter, standard in many tools (dbt uses `sources`).
- Rename `analysis_tasks` -> `validate`.
  - Rationale: Describes the *action* being performed. "I want to validate these datasets".

### 2. Task-level fields

- Rename `default_metrics` -> `checks`.
  - Rationale: "Checks" is a common term in data quality (Great Expectations, Soda). It implies both boolean validation and metric calculation.
- Keep `column_metrics` for now, but consider `columns` as a shorthand.

### 3. Backward compatibility

- The old keys (`data_sources`, `analysis_tasks`, `default_metrics`) will remain supported as aliases for at least one major version.
- A migration tool (`heldtospec migrate config`) will be provided to update existing YAML files.

Note (0.4.0): `heldtospec migrate config` (also available as the
`--migrate-config` flag) upgrades older config schema versions. It does not
rename these keys; the old spellings are still accepted as aliases.

### Example comparison

**Old:**
```yaml
data_sources:
  - name: my_data
    files: ...

analysis_tasks:
  - name: task1
    dataset: my_data
    scope: each_column
    default_metrics:
      - row_count
      - column_null_percentage
```

**New:**
```yaml
sources:
  - name: my_data
    files: ...

validate:
  - name: task1
    dataset: my_data
    scope: each_column
    checks:
      - row_count
      - column_null_percentage
```

## Consequences

**Positive**:
- Config files will be more concise and readable.
- Terminology aligns better with user intent ("validate", "checks").
- Lower cognitive load for new users.

**Negative**:
- Breaking change for users who don't update (mitigated by aliases).
- Documentation needs comprehensive updates.
- Internal code needs to handle both sets of keys during the transition.

## Alternatives considered

- `measure` instead of `checks`: `measure` implies calculating statistics, while `checks` implies validation rules. Since HeldToSpec does both, `checks` is slightly more generic and action-oriented.
- `datasets` instead of `sources`: `datasets` is also good, but `sources` implies the *origin* of the data, which fits well with the file/db definitions.
