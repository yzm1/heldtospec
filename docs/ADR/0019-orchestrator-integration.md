# 19. Orchestrator integration approach

Date: 2026-01-04

## Status

Accepted (amended 2026-08-24)

## Context

Data teams use workflow orchestrators (Airflow, Dagster, Prefect) to schedule and monitor pipelines. HeldToSpec needs to integrate cleanly without:
1. Coupling core to any specific orchestrator
2. Requiring users to learn orchestrator internals
3. Bloating core with optional dependencies

## Decision

### Principle: Python API is the integration point

HeldToSpec core provides a clean programmatic entry point:

```python
from pathlib import Path

from heldtospec import RootConfig, validate


result = validate(Path("config.yaml"))

config = RootConfig.model_validate(config_mapping)
result = validate(config)
```

`validate()` accepts a path string, `Path`, or validated `RootConfig`, and
returns one `ValidationResult`. A raw mapping must first be validated with
`RootConfig.model_validate()`. Runtime policy is configured in the HeldToSpec
configuration or by the orchestrator; `validate()` has no `fail_fast`
argument.

All orchestrator integrations call this API from a native Python task.

### No orchestrator-specific packages

The original proposal called for separate `heldtospec-airflow`, `heldtospec-dagster`,
and `heldtospec-prefect` distributions. Maintainers rejected that package split. It
would duplicate a small Python wrapper three times and create release and
compatibility obligations without adding a capability unavailable through
the public API.

The supported integration is therefore:

1. Install HeldToSpec and the required source extras in the worker environment.
2. Call `heldtospec.validate(...)` inside the orchestrator's native Python task.
3. Fail or branch on `result.passed`, and persist only the result details the
   workflow needs.

### Why not extensible operators?

Operators are **not** user-extensible because:
1. Each orchestrator has its own plugin/operator pattern
2. Users don't "extend" operators; they configure them
3. The extension point is the config file and Python API

### Example

```python
import heldtospec


def quality_gate() -> dict[str, int | bool]:
    result = heldtospec.validate("config/orders.yaml")
    if not result.passed:
        raise ValueError(
            f"HeldToSpec failed with exit code {result.exit_code} and "
            f"{len(result.violations)} violation(s)"
        )
    return {
        "passed": result.passed,
        "metric_count": len(result.results),
        "violation_count": len(result.violations),
    }
```

Airflow, Dagster, and Prefect examples using their native task abstractions are
maintained in [Orchestrator Integration](../ORCHESTRATORS.md).

## Consequences

### Positive
- Core stays orchestrator-agnostic
- Integrations follow each orchestrator's native task and retry patterns
- No orchestrator dependencies or wrapper packages are required
- The same versioned `ValidationResult` contract is used everywhere

### Negative
- Users write a small native task wrapper
- HeldToSpec cannot provide one cross-orchestrator operator configuration

### Mitigations
- Maintain copyable examples for Airflow, Dagster, and Prefect
- Keep the programmatic result contract stable and version its serialized form

## References

- Task Tracker 11.2: Workflow Orchestrator Packages
- ADR-0016: Package Split Strategy
- [Current orchestrator guide](../ORCHESTRATORS.md)
