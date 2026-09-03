# 8. Strategy simplification

Date: 2024-05-22

## Status

Accepted

## Context

The initial view strategy names (`slice_column_iterative`, `slice_aggregate`, `predictor_target_correlation`) were verbose and internal-facing. Users found them confusing and hard to remember.

## Decision

We will rename the core strategies to be more user-friendly:
- `slice_column_iterative` -> `columns`
- `slice_aggregate` -> `aggregate` (or `agg`)
- `predictor_target_correlation` -> `correlation` (or `corr`)

We will implement an alias system to support both the new names and backward compatibility for a transition period.

## Consequences

### Positive
- Improved developer experience (DX) and readability of configs.
- Less typing for users.

### Negative
- Requires maintaining a mapping of aliases.
- Need to deprecate old names eventually.

## References

- Roadmap v1.0, Phase 4.3
