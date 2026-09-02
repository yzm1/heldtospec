# 10. CLI Structure

Date: 2024-05-22

## Status

Accepted

## Context

The CLI interface needs to be consistent and follow standard conventions to be easily usable and scriptable.

## Decision

We will standardize the CLI using `argparse` (or `click`/`typer` if needed, but `argparse` is currently used).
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
