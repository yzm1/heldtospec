# 8. Strategy simplification

Date: 2024-05-22

## Status

Superseded in part by [ADR-0029](0029-rename-view-strategies-to-scope.md).

Note (0.4.0): ADR-0029 replaced these names with `each_column`, `per_group`,
`table`, `column_range` and `correlation`. `columns` and `aggregate` remain as
legacy aliases; the short `agg` and `corr` aliases proposed below were never
registered.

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
