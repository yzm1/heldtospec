# Orchestrator Integration

Quivra does not require orchestrator-specific packages. Call the public
`quivra.validate(...)` API inside an Airflow task, Dagster asset, or Prefect
task, then fail or branch on `result.passed`.

## Result contract

```python
from pathlib import Path

import quivra

result = quivra.validate(Path("config/orders.yaml"))

summary = {
    "passed": result.passed,
    "exit_code": result.exit_code,
    "metric_count": len(result.results),  # Polars DataFrame rows
    "violation_count": len(result.violations),
}

for violation in result.violations:
    print(
        f"{violation['metric']} on {violation['column']}: "
        f"{violation['value']} violates "
        f"{violation['threshold_type']} {violation['threshold']}"
    )
```

`ValidationResult` exposes:

- `passed`: `True` only when the run exits successfully
- `status`: stable semantic status string
- `results`: a Polars `DataFrame`, with one row per metric result
- `records`: ordered JSON-safe records with task, slice, status, duration,
  error, and metric identity
- `violations`: threshold-violation dictionaries
- `exit_code`: the overall numeric [Quivra exit code](CLI.md#exit-codes),
  including required-action policy
- `validation_exit_code`: the data-quality exit code before result actions
- `config`: the resolved `RootConfig`
- `config_identity`: deterministic SHA-256 identity of that configuration
- `metadata`: run identity, timing, and producer metadata
- `task_outcomes` and `action_outcomes`: terminal task and external-effect
  outcomes
- `to_dict()` and `to_json()`: serialization helpers

## Apache Airflow

Use a `PythonOperator` for a hard quality gate:

```python
from pathlib import Path

from airflow.operators.python import PythonOperator
import quivra

CONFIG = Path("/opt/airflow/dags/config/orders.yaml")


def validate_orders(**context):
    result = quivra.validate(CONFIG)
    summary = {
        "passed": result.passed,
        "metric_count": len(result.results),
        "violations": result.violations,
    }
    context["ti"].xcom_push(key="quality_summary", value=summary)

    if not result.passed:
        raise ValueError(
            f"Quivra failed with {len(result.violations)} violation(s); "
            f"exit code {result.exit_code}"
        )


validate_task = PythonOperator(
    task_id="validate_orders",
    python_callable=validate_orders,
)
```

For conditional routing, return the downstream task id from a
`BranchPythonOperator`:

```python
def choose_path():
    result = quivra.validate(CONFIG)
    return "load_orders" if result.passed else "handle_quality_failure"
```

Only put JSON-serializable summaries into XCom. A Polars DataFrame should be
written to a durable output instead of being sent through XCom.

## Dagster

Raise from an asset to prevent dependent assets from materializing:

```python
from dagster import AssetExecutionContext, asset
import quivra


@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    result = quivra.validate("config/orders.yaml")

    context.add_output_metadata(
        {
            "quality_passed": result.passed,
            "metric_count": len(result.results),
            "violation_count": len(result.violations),
            "quivra_exit_code": result.exit_code,
        }
    )

    if not result.passed:
        raise ValueError(f"Quivra reported {len(result.violations)} violation(s)")

    return raw_orders
```

## Prefect

Wrap validation in a task and return a small summary:

```python
from prefect import flow, task
import quivra


@task
def quality_gate(config_path: str) -> dict:
    result = quivra.validate(config_path)
    if not result.passed:
        raise ValueError(f"Quivra reported {len(result.violations)} violation(s)")
    return {
        "metric_count": len(result.results),
        "violation_count": len(result.violations),
    }


@flow
def pipeline():
    quality_gate("config/orders.yaml")
    # Run downstream work after the gate succeeds.
```

Use the orchestrator's own retry mechanism for transient storage or network
failures. Configuration errors and threshold violations normally should not be
retried without changing the input or configuration.

## Error handling

Configuration loading can raise a `QuivraError` subclass. Threshold violations
are normal validation results and are represented by `passed == False` rather
than an exception from `validate()`.

```python
import quivra

try:
    result = quivra.validate("config/orders.yaml")
except quivra.ConfigError as exc:
    raise RuntimeError(f"Invalid Quivra configuration: {exc}") from exc
except quivra.QuivraError as exc:
    raise RuntimeError(f"Quivra could not run: {exc}") from exc

if not result.passed:
    raise ValueError(result.to_json())
```

## Operational guidance

- Resolve config and data paths explicitly in the worker environment.
- Install Quivra and all source-specific extras in every worker image.
- Keep secrets in the orchestrator's secret store and reference them through
  environment variables supported by the config.
- Log `exit_code`, metric count, and violation count. Store `result.results`
  separately when historical metric-level detail is required.
- Use a separate configuration for each quality gate when its source or
  thresholds differ.

Runnable repository examples are under
[`examples/orchestration/`](https://github.com/yzm1/quivra/tree/main/examples/orchestration).

## See also

- [Library Usage](LIBRARY_USAGE.md)
- [Configuration Reference](CONFIG_REFERENCE.md)
- [Deployment](DEPLOYMENT.md)
