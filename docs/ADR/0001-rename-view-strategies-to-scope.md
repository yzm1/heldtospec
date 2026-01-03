# ADR 001: Rename View Strategies to Scope

**Status**: Accepted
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

3.  **Consolidate Functionality**:
    - `each_column` will support an optional `column_range` parameter, absorbing `slice_column_iterative`.
    - `table` will support an optional `column_range` parameter (defaulting to all columns), absorbing `slice_aggregate` and generalizing it.

## Consequences

**Positive**:
- Simpler, more intuitive configuration.
- Reduced number of strategies to maintain.
- Clearer distinction between "iterating over columns" (`each_column`) and "treating columns as a set" (`table`).

**Negative**:
- Breaking change for existing configurations (though aliases will be provided).
- Requires migration of existing configs.

## Implementation Plan

1.  Update `ViewStrategy` subclasses to use new names (or map new names to them).
2.  Update `AnalysisTask` model to accept `scope`.
3.  Update `registry.py` or `strategies.py` to handle the new mapping.
4.  Add `column_range` support to `ColumnGlobalStrategy` (renamed/aliased to `each_column`).
5.  Update `SliceAggregateStrategy` (renamed/aliased to `table`) to handle missing `column_range` (default to all).
