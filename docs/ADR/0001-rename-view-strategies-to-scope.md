# ADR 001: Rename View Strategies to Scope

**Status**: Accepted (implemented; aligned 2026-08-25)
**Date**: 2024-05-23
**Author**: GitHub Copilot

## Context

The current configuration uses the `view` key to define how data is sliced and presented to metrics. The values for `view` correspond to internal class names or verbose aliases:
- `column_global` (alias `columns`)
- `grouped_column_iterative` (alias `grouped`)
- `slice_column_iterative`
- `slice_aggregate` (alias `aggregate`)
- `predictor_target_correlation`

This terminology is implementation-heavy ("strategy", "iterative", "global") rather than user-centric ("scope", "context"). Additionally, the distinction between `column_global` and `slice_column_iterative` is purely whether a column range is applied, which should be an option, not a separate strategy.

## Decision

1.  **Rename `view` to `scope`**: The top-level configuration key for defining the data context will be `scope`. `view` will be supported as a deprecated alias.

2.  **Adopt User-Centric Vocabulary**:
    - `each_column`: Replaces `column_global` and `slice_column_iterative`. It implies the metrics are calculated for each column individually.
    - `per_group`: Replaces `grouped_column_iterative`. It implies metrics are calculated for each group.
    - `table`: Replaces `slice_aggregate`. It implies metrics are calculated on the table (or slice) as a whole.
    - `correlation`: Replaces `predictor_target_correlation`.

3.  **Expose Range Slicing Explicitly**:
    - `column_range` replaces `slice_column_iterative` and requires a
      `scope_options.column_range` value.
    - `table` replaces `slice_aggregate`; it accepts an optional
      `scope_options.column_range` and otherwise uses all columns.

## Consequences

**Positive**:
- Simpler, more intuitive configuration.
- Reduced number of strategies to maintain.
- Clearer distinction between "iterating over columns" (`each_column`) and "treating columns as a set" (`table`).

**Negative**:
- Breaking change for existing configurations (though aliases will be provided).
- Requires migration of existing configs.

## Implementation Status

Implemented. `AnalysisTask` serializes the field as `scope` and accepts `view`
as a legacy input alias. The registry exposes `each_column`, `per_group`,
`column_range`, `table`, and `correlation`, while retaining the original
internal names and the short `columns`, `grouped`, and `aggregate` aliases for
backward compatibility. Current public configuration uses the user-centric
names.
