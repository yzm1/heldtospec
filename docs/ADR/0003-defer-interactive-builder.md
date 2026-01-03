# 3. Defer Interactive Builder

Date: 2024-05-22

## Status

Accepted

## Context

An interactive configuration builder was initially planned for the v0.1 release to help users generate YAML configuration files. However, the initial implementation was brittle and added significant complexity to the codebase at a time when the core configuration schema was still evolving.

## Decision

We decided to remove the interactive builder from the v0.2 release scope. It will be re-introduced in a later version (targeted for v1.0 or Phase 5) using a robust library like `questionary`.

## Consequences

### Positive
- Reduces immediate maintenance burden.
- Allows the configuration schema to stabilize before building tooling around it.
- Focuses development effort on core validation and execution logic.

### Negative
- New users must manually author YAML configuration files, which has a steeper learning curve.
- Lack of a "quick start" wizard.

## References

- Roadmap v1.0, Phase 0.2
