# 10. CLI structure

Date: 2024-05-22

## Status

Accepted

## Context

The CLI interface needs consistent, conventional behavior for interactive and
scripted use.

## Decision

The project standardizes the CLI on `argparse`.
- The main entry point is `heldtospec`.
- Configuration is passed via `-c` or `--config`.
- Output format is controlled via `--format`.
- Exit codes will be semantic (0=Success, 1=Config Error, 2=Data Error, 3=Threshold Violation).

## Consequences

### Positive
- Predictable behavior for users and CI systems.
- Semantic exit codes allow CI pipelines to fail appropriately based on the type of error.

### Negative
- Requires strict adherence to the spec during development.

## References

- Roadmap v1.0, Phase 5.2
