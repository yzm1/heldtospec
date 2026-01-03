# 9. Unified Column Filtering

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

## Consequences

### Positive
- Highly flexible configuration.
- Reduces repetition in YAML files (DRY).

### Negative
- Increases complexity of the view strategy implementation.
- Regex can be error-prone for users if not carefully tested.

## References

- Roadmap v1.0, Phase 4.2
