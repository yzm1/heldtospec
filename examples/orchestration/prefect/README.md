# Prefect integration examples

This directory contains examples of integrating HeldToSpec with Prefect for data quality validation in modern Python data pipelines.

## Overview

[Prefect](https://www.prefect.io/) is a modern workflow orchestration framework designed for dataflow automation. These examples demonstrate how to use HeldToSpec for data quality validation within Prefect flows, following best practices for production data pipelines.

### Why Prefect + HeldToSpec?

- **Python-native**: Both tools are pure Python, no YAML DAGs
- **Type safety**: Full IDE support and type checking
- **Observability**: Rich logging, artifacts, and failure tracking
- **Dynamic workflows**: Conditional execution based on validation results
- **Modern patterns**: Async support, subflows, deployment automation

## Prerequisites

- Python 3.11, 3.12 or 3.13 (Prefect 2 fails at import on Python 3.14)
- Prefect 2.14.x
- HeldToSpec 0.4.0+

## Installation

```bash
cd examples/orchestration/prefect
python -m pip install -r requirements.txt
python -m pip install heldtospec

# Contributors working in a checkout can install the repository instead:
# python -m pip install -e ../../..
```

### Verify installation

```bash
prefect version
python -c "import heldtospec; print(heldtospec.__version__)"
```

## Quick start

### 1. Run simple validation flow

```bash
cd examples/orchestration/prefect

# Run directly (local execution)
python flows/simple_validation.py
```

Expected output:
```
Starting ETL pipeline with validation
Extracting data from data/orders_raw.csv
Transforming data...
Running HeldToSpec validation with config: config/orders_validation.yaml
Validation status: PASSED
Total metrics evaluated: 4
Loading data from data/orders.csv
Pipeline completed successfully: loaded
```

### 2. Launch Prefect UI

For a better experience with visualization and monitoring:

```bash
# Start Prefect server (Terminal 1)
prefect server start

# Deploy and run flow (Terminal 2)
cd examples/orchestration/prefect
python flows/simple_validation.py
```

Access UI at: http://localhost:4200

## Examples

### 1. Simple validation (`simple_validation.py`)

**Pipeline:** `extract` → `transform` → `validate` → `load`

This demonstrates the basic pattern:
- **extract_data**: Simulated data extraction
- **transform_data**: Data transformation logic
- **validate_data**: HeldToSpec validation as a quality gate
- **load_data**: Load to destination (only runs if validation passed)

**Key Features:**
- ✓ Task-based pipeline structure
- ✓ Validation as quality gate
- ✓ Failure prevents downstream execution
- ✓ Comprehensive logging
- ✓ Return values passed between tasks

**Run:**
```bash
python flows/simple_validation.py
```

**What happens if validation fails?**
- `validate_data` task raises `ValueError`
- Flow execution stops
- `load_data` never runs
- Error is logged with violation details

### 2. Quality gates (`quality_gates.py`)

**Pipeline:** 
```
extract → validate_source → transform → validate_output → load
```

This demonstrates multi-stage integration patterns:
- **Two validation checkpoints**: Before and after transformation
- **Early failure detection**: Catches bad source data immediately
- **Output verification**: Ensures transformations are correct
- **Prefect Artifacts**: Rich markdown reports in UI

**Key Features:**
- ✓ Multi-stage validation
- ✓ Prefect artifacts for reporting
- ✓ Fail-fast on bad source data
- ✓ Comprehensive error handling
- ✓ Explicit validation gates

**Run:**
```bash
python flows/quality_gates.py
```

**With Prefect UI:**
```bash
# Terminal 1: Start server
prefect server start

# Terminal 2: Run flow
python flows/quality_gates.py
```

Then view the markdown artifacts in the Prefect UI for detailed validation reports.

## Understanding the integration

### Core pattern: validation as a task

```python
from prefect import task
from heldtospec import validate


@task(name="validate_data")
def validate_data(config_path: str) -> dict:
    """Run HeldToSpec validation as a Prefect task."""
    result = validate(config_path)

    # Fail task if validation fails
    if not result.passed:
        raise ValueError(f"Validation failed: {len(result.violations)} violations")

    return {"passed": True, "metrics": len(result.results)}
```

### Task dependencies

Prefect automatically creates a dependency graph based on function parameters:

```python
@flow
def pipeline():
    extract_result = extract_data()
    transform_result = transform_data(extract_result)  # Waits for extract
    validation_result = validate_data(transform_result)  # Waits for transform
    load_data(validation_result)  # Waits for validation
```

### Error handling

When validation fails:

```python
# Validation task raises exception
if not result.passed:
    raise ValueError("Validation failed")

# Flow execution stops
# Downstream tasks are skipped
# Error appears in Prefect UI with full context
```

## Advanced patterns

### 1. Conditional loading based on metric

```python
@task
def validate_with_critical_metrics(config_path: str) -> dict:
    """Fail only when a selected metric violates its threshold."""
    result = validate(config_path)

    critical_metrics = {"row_count", "column_null_percentage"}
    critical_violations = [
        violation
        for violation in result.violations
        if violation["metric"] in critical_metrics
    ]

    if critical_violations:
        raise ValueError(f"Critical violations: {len(critical_violations)}")

    return {
        "passed": len(critical_violations) == 0,
        "other_violations": len(result.violations) - len(critical_violations),
    }
```

### 2. Parallel validation

```python
from prefect import flow, task


@flow
def parallel_validation():
    """Validate multiple datasets in parallel."""
    # These run concurrently
    val1 = validate_data.submit("config1.yaml")
    val2 = validate_data.submit("config2.yaml")
    val3 = validate_data.submit("config3.yaml")

    # Wait for all validations
    results = [val1.result(), val2.result(), val3.result()]

    # Proceed only if all passed
    if all(r["passed"] for r in results):
        load_data()
```

### 3. Retry on transient failures

```python
@task(name="validate_data", retries=3, retry_delay_seconds=60)
def validate_data(config_path: str) -> dict:
    """Retry validation on transient errors (e.g., network issues)."""
    return validate(config_path)
```

### 4. Validation artifacts

```python
from prefect.artifacts import create_markdown_artifact


@task
def validate_with_artifact(config_path: str) -> dict:
    result = validate(config_path)

    # Create rich markdown report
    markdown = f"""# Validation Report
**Status**: {"✅ PASSED" if result.passed else "❌ FAILED"}
**Metrics**: {len(result.results)}
**Violations**: {len(result.violations)}
"""

    create_markdown_artifact(
        key="validation-report",
        markdown=markdown,
        description="Data quality validation results",
    )

    return {"passed": result.passed}
```

## Deployment

### Deploy to Prefect Cloud

```bash
# Login to Prefect Cloud
prefect cloud login

# Deploy flow
prefect deploy flows/simple_validation.py:etl_with_validation \
    --name "ETL with Validation" \
    --pool "default-agent-pool" \
    --cron "0 9 * * *"  # Daily at 9 AM
```

### Deploy to self-hosted server

```bash
# Start Prefect server
prefect server start

# Create deployment
prefect deployment build flows/simple_validation.py:etl_with_validation \
    --name "ETL Pipeline" \
    --output etl-deployment.yaml

# Apply deployment
prefect deployment apply etl-deployment.yaml

# Start agent
prefect agent start --pool default-agent-pool
```

## Configuration

### Flow parameters

Both examples support runtime parameters:

```python
# Simple validation
from flows.simple_validation import etl_with_validation

etl_with_validation(source_path="custom/path.csv", config_path="custom/config.yaml")

# Quality gates
from flows.quality_gates import multi_stage_validation_pipeline

multi_stage_validation_pipeline(
    source_path="custom/customers.csv",
    source_validation_config="custom/source.yaml",
    output_validation_config="custom/output.yaml",
)
```

### Environment variables

Set these for production deployments:

```bash
export PREFECT_API_URL="https://api.prefect.cloud/api/accounts/{account_id}/workspaces/{workspace_id}"
export PREFECT_API_KEY="your-api-key"
```

## Monitoring & observability

### Prefect UI features

1. **Flow Runs**: Real-time execution visualization
2. **Task Details**: Individual task logs and results
3. **Artifacts**: Validation reports as markdown
4. **Alerts**: Email/Slack notifications on failure
5. **Logs**: Searchable, structured logging

### Custom logging

```python
from prefect import get_run_logger


@task
def validate_data(config_path: str):
    logger = get_run_logger()

    logger.info("Starting validation...")
    result = validate(config_path)

    if result.violations:
        logger.warning(f"Found {len(result.violations)} violations")
        for v in result.violations:
            logger.warning(f"  {v['metric']}: {v['value']}")

    return result
```

## Troubleshooting

### Flow fails silently

**Symptoms**: Flow completes but validation didn't run  
**Solution**: Ensure task has proper dependencies via function parameters

```python
# ❌ Wrong - no dependency
validate_result = validate_data(config)
transform_result = transform_data()  # Doesn't wait for validation

# ✅ Correct - explicit dependency
validate_result = validate_data(config)
transform_result = transform_data(validate_result)  # Waits
```

### Validation always passes

**Symptoms**: `validate_data` task succeeds even with violations  
**Solution**: Add explicit failure check

```python
@task
def validate_data(config_path: str):
    result = validate(config_path)
    
    # Must explicitly raise on failure
    if not result.passed:
        raise ValueError("Validation failed")
    
    return result
```

### Tasks run in wrong order

**Symptoms**: Load runs before validation  
**Solution**: Use task results as inputs

```python
# ❌ Wrong - parallel execution
validate_data(config)
load_data()  # Runs immediately

# ✅ Correct - sequential execution
val_result = validate_data(config)
load_data(val_result)  # Waits for validation
```

### First run fails with `TimeoutError`

**Symptoms**: The first `python flows/...` run ends in a `TimeoutError` from `asgi_lifespan`  
**Solution**: Run it again. Without a server, Prefect 2 starts a temporary local
API and creates its database on first use. On a slow disk that can take longer
than Prefect's fixed 30-second startup limit. Later runs reuse the database.

## Next steps

1. **Customize validation configs**: Modify `config/*.yaml` for your data
2. **Add more quality gates**: Insert validation at multiple pipeline stages
3. **Deploy to cloud**: Use Prefect Cloud for production deployment
4. **Set up alerts**: Configure Slack/email notifications
5. **Monitor performance**: Track validation execution time

## Resources

- [Prefect Documentation](https://docs.prefect.io/)
- [Prefect Cloud](https://www.prefect.io/cloud/)
- [HeldToSpec Documentation](../../../docs/)
- [Task Runners](https://docs.prefect.io/concepts/task-runners/)
- [Deployments Guide](https://docs.prefect.io/concepts/deployments/)

## See also

- [Airflow Integration](../airflow/) - Traditional task-based orchestration
- [Dagster Integration](../dagster/) - Asset-based orchestration
- [HeldToSpec CLI Usage](../../../docs/CLI.md)
- [Custom Metrics](../../../docs/CUSTOM_METRICS.md)
