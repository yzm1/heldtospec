# 12. Enhanced metric registration

Date: 2024-05-22

## Status

Accepted

## Context

Initially, the metric registry relied on parsing the first line of a function's docstring to get a description for the CLI. This was brittle, mixed internal documentation with user-facing descriptions, and made it hard to add structured metadata (like parameter schemas) later.

## Decision

We will enhance the `@register` decorator to accept an optional `description` parameter. We will also introduce a `MetricMetadata` dataclass to store the callable, name, description, and future metadata fields in the registry.

## Consequences

### Positive
- Clear separation between code documentation and user-facing descriptions.
- Extensible registry structure (ready for parameter schemas).
- Better CLI output (`--list-metrics`).

### Negative
- Slightly more verbose registration syntax if descriptions are used.

## References

- PLAN_register_decorator_description.md
