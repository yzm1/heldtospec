# Orchestrator integration

HeldToSpec does not require orchestrator-specific packages. Integrate it at
either of two boundaries:

- launch the installed `heldtospec` command (`heldtospec.exe` on Windows) from
  any orchestrator or job runner, then branch on its process exit code and
  collect a structured output; or
- call `heldtospec.validate(...)` inside a Python task, then branch on
  `result.passed` and use the in-memory result.

The process boundary does not require the pipeline or orchestrator to use
Python.

## Process integration from any job runner

```bash
heldtospec -c config/orders.yaml --format json --out results.json
```

Exit code `0` means the gate passed. Other semantic codes distinguish invalid
configuration, input failures, threshold violations, plugin failures, timeouts,
and cancellation. See the [CLI reference](CLI.md#exit-codes) before deciding
which nonzero codes a workflow should retry or handle specially. Use JSON or
YAML for general automation and JUnit when the runner natively understands test
reports.

## Python result contract

```python
from pathlib import Path

import heldtospec

result = heldtospec.validate(Path("config/orders.yaml"))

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
- `exit_code`: the overall numeric [HeldToSpec exit code](CLI.md#exit-codes),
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
import heldtospec

CONFIG = Path("/opt/airflow/dags/config/orders.yaml")


def validate_orders(**context):
    result = heldtospec.validate(CONFIG)
    summary = {
        "passed": result.passed,
        "metric_count": len(result.results),
        "violations": result.violations,
    }
    context["ti"].xcom_push(key="quality_summary", value=summary)

    if not result.passed:
        raise ValueError(
            f"HeldToSpec failed with {len(result.violations)} violation(s); "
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
    result = heldtospec.validate(CONFIG)
    return "load_orders" if result.passed else "handle_quality_failure"
```

Only put JSON-serializable summaries into XCom. A Polars DataFrame should be
written to a durable output instead of being sent through XCom.

## Dagster

Raise from an asset to prevent dependent assets from materializing:

```python
from dagster import AssetExecutionContext, asset
import heldtospec


@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    result = heldtospec.validate("config/orders.yaml")

    context.add_output_metadata(
        {
            "quality_passed": result.passed,
            "metric_count": len(result.results),
            "violation_count": len(result.violations),
            "heldtospec_exit_code": result.exit_code,
        }
    )

    if not result.passed:
        raise ValueError(f"HeldToSpec reported {len(result.violations)} violation(s)")

    return raw_orders
```

## Prefect

Wrap validation in a task and return a small summary:

```python
from prefect import flow, task
import heldtospec


@task
def quality_gate(config_path: str) -> dict:
    result = heldtospec.validate(config_path)
    if not result.passed:
        raise ValueError(f"HeldToSpec reported {len(result.violations)} violation(s)")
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

Configuration loading can raise a `HeldToSpecError` subclass. Threshold violations
are normal validation results and are represented by `passed == False` rather
than an exception from `validate()`.

```python
import heldtospec

try:
    result = heldtospec.validate("config/orders.yaml")
except heldtospec.ConfigError as exc:
    raise RuntimeError(f"Invalid HeldToSpec configuration: {exc}") from exc
except heldtospec.HeldToSpecError as exc:
    raise RuntimeError(f"HeldToSpec could not run: {exc}") from exc

if not result.passed:
    raise ValueError(result.to_json())
```

## Operational guidance

- Resolve config and data paths explicitly in the worker environment.
- Install HeldToSpec and all source-specific extras in every worker image.
- Keep secrets in the orchestrator's secret store and reference them through
  environment variables supported by the config.
- Log `exit_code`, metric count, and violation count. Store `result.results`
  separately when historical metric-level detail is required.
- Use a separate configuration for each quality gate when its source or
  thresholds differ.

Runnable repository examples are under
[`examples/orchestration/`](https://github.com/yzm1/heldtospec/tree/main/examples/orchestration).

## See also

- [Library Usage](LIBRARY_USAGE.md)
- [Configuration Reference](CONFIG_REFERENCE.md)
- [Deployment](DEPLOYMENT.md)
