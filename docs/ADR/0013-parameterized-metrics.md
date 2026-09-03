# 13. Parameterized metrics

Date: 2024-05-22

## Status

Accepted

## Context

Many data quality checks require configuration (e.g., "check if column matches regex X", "check if value is between Y and Z"). Creating separate metric functions for every variation is impossible.

## Decision

We will support parameterized metrics.
1.  **Configuration**: Allow metrics to be specified as objects with parameters in YAML (e.g., `{name: "regex_match", params: {pattern: "^foo"}}`) in addition to simple strings.
2.  **Execution**: The evaluator will parse these specifications and inject parameters as `**kwargs` when calling the metric function.
3.  **Validation**: We will eventually validate parameters against a schema defined in the registry.

## Consequences

### Positive
- Significantly increases the expressiveness of the tool.
- Reduces the number of distinct metric functions needed.

### Negative
- Increases complexity of the configuration schema and evaluator logic.
- Metrics must be written to accept `**kwargs` or specific named arguments.

## References

- PLAN_parameter_injection_evaluator.md
