# 11. Project Non-Goals

Date: 2024-05-22

## Status

Accepted

## Context

To ensure the project remains focused and deliverable, it is important to explicitly define what is *out of scope* for the v1.0 release.

## Decision

The following features are explicitly excluded from the v1.0 scope:
- **GUI/Web Interface**: We are a CLI-first tool.
- **Scheduling**: We rely on external schedulers (Airflow, cron).
- **Alerting**: We provide exit codes and structured output; alerting is the responsibility of the caller (CI/CD).
- **ETL/Transforms**: We are a quality tool, not a transformation engine.
- **Multi-language SDKs**: Python only.
- **Streaming/Real-time**: Batch processing only.

## Consequences

### Positive
- Prevents scope creep.
- Allows the team to focus on core quality and reliability.

### Negative
- Some users may find the tool less "all-in-one".

## References

- Roadmap v1.0, Appendix B
