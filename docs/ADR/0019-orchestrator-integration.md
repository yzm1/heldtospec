# 19. Orchestrator Integration Approach

Date: 2026-01-04

## Status

Accepted

## Context

Data teams use workflow orchestrators (Airflow, Dagster, Prefect) to schedule and monitor pipelines. Quivra needs to integrate cleanly without:
1. Coupling core to any specific orchestrator
2. Requiring users to learn orchestrator internals
3. Bloating core with optional dependencies

## Decision

### Principle: Python API is the Integration Point

Quivra core provides a clean programmatic entry point:

```python
from quivra import validate

results = validate("config.yaml")  # Returns ValidationResults
results = validate(config_dict)  # Also accepts dict
results = validate(config_path, fail_fast=True)
```

All orchestrator integrations call this API.

### Separate Packages per Orchestrator

| Package | Provides | Dependencies |
|---------|----------|--------------|
| `quivra-airflow` | `QuivraValidateOperator` | apache-airflow |
| `quivra-dagster` | `quivra_resource`, `@quivra_asset` | dagster |
| `quivra-prefect` | `@task` wrapper, `QuivraTask` | prefect |

### Why Not Extensible Operators?

Operators are **not** user-extensible because:
1. Each orchestrator has its own plugin/operator pattern
2. Users don't "extend" operators; they configure them
3. The extension point is the config file and Python API

### Example: Airflow

```python
from quivra_airflow import QuivraValidateOperator

validate_orders = QuivraValidateOperator(
    task_id="validate_orders",
    config_path="/path/to/config.yaml",
    fail_on_error=True,
)
```

### Example: Dagster

```python
from quivra_dagster import quivra_resource, quivra_asset


@quivra_asset(config_path="orders.yaml")
def validated_orders(context):
    # Asset materializes after validation passes
    return context.resources.quivra.results
```

### Example: Prefect

```python
from quivra_prefect import validate_task


@flow
def my_pipeline():
    results = validate_task("config.yaml")
    if not results.passed:
        raise ValueError("Validation failed")
```

## Consequences

### Positive
- Core stays orchestrator-agnostic
- Each integration follows native patterns
- Users install only what they need
- Separate release cycles per orchestrator

### Negative
- Multiple packages to maintain
- Must track breaking changes in each orchestrator
- Integration tests require orchestrator installations

### Mitigations
- Pin orchestrator version ranges conservatively
- Use orchestrator's official testing utilities
- Document minimum supported versions

## References

- Task Tracker 11.2: Workflow Orchestrator Packages
- ADR-0016: Package Split Strategy
