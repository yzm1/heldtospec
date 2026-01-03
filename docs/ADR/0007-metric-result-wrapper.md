# 7. MetricResult Wrapper

Date: 2024-05-22

## Status

Accepted

## Context

Initially, metrics returned raw values (floats, ints). This made it difficult to attach metadata (like the metric name, execution time, or error messages) to the result, and made the evaluator logic complex as it had to handle various return types.

## Decision

We will standardize metric outputs by wrapping them in a `MetricResult` class (or Pydantic model). This class will contain the value, the metric name, and potentially other metadata.

## Consequences

### Positive
- Uniform interface for the evaluator.
- Extensible: we can add fields like `execution_time`, `tags`, or `error` without breaking consumers.
- Better type safety.

### Negative
- Existing metrics need to be refactored to return this wrapper (or a decorator can handle it).
- Slightly more verbose implementation for simple metrics.

## References

- Roadmap v1.0, Phase 3.5
