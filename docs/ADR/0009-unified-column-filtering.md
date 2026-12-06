# 9. Unified column filtering

Date: 2024-05-22

## Status

Accepted

## Context

Users need flexible ways to select which columns to apply metrics to. Sometimes they want all columns, sometimes a specific list, and sometimes columns matching a pattern (e.g., "all columns starting with `amt_`").

## Decision

We will implement a unified column filtering mechanism within the `view_strategies`. This will support:
- Explicit lists of column names.
- Regex patterns (e.g., `^score_.*$`).
- Exclusion lists.

Note (0.4.0): the `view_strategies` module no longer exists; ADR-0029 renamed
view strategies to scopes. The filter lives in the shared `Scope` base class.
A task sets it with `scope_options.columns` and `scope_options.exclude_columns`,
each taking column names or regex patterns.

## Consequences

### Positive
- Highly flexible configuration.
- Reduces repetition in YAML files (DRY).

### Negative
- Increases complexity of the view strategy implementation.
- Regex can be error-prone for users if not carefully tested.
