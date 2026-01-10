# Prefect Integration Examples

This directory contains examples of integrating Quivra with Prefect for data quality validation in modern Python data pipelines.

## Overview

[Prefect](https://www.prefect.io/) is a modern workflow orchestration framework designed for dataflow automation. These examples demonstrate how to use Quivra for data quality validation within Prefect flows, following best practices for production data pipelines.

### Why Prefect + Quivra?

- **Python-native**: Both tools are pure Python, no YAML DAGs
- **Type safety**: Full IDE support and type checking
- **Observability**: Rich logging, artifacts, and failure tracking
- **Dynamic workflows**: Conditional execution based on validation results
- **Modern patterns**: Async support, subflows, deployment automation

## Prerequisites

- Python 3.10+
- Prefect 2.14+
- Quivra 0.3.0+

## Installation

### Option 1: Install from requirements.txt

```bash
cd examples/orchestration/prefect
pip install -r requirements.txt

# Install Quivra from repository root (for local development)
pip install -e ../../..
```

### Option 2: Install dependencies individually

```bash
pip install prefect>=2.14.0
pip install quivra>=0.3.0
```

### Verify Installation

```bash
prefect version
python -c "import quivra; print(quivra.__version__)"
```

## Quick Start

### 1. Run Simple Validation Flow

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
Running Quivra validation with config: config/orders_validation.yaml
Validation status: PASSED
Total metrics evaluated: 5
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

### 1. Simple Validation (`simple_validation.py`)

**Pipeline:** `extract` → `transform` → `validate` → `load`

This demonstrates the basic pattern:
- **extract_data**: Simulated data extraction
- **transform_data**: Data transformation logic
- **validate_data**: Quivra validation as a quality gate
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

### 2. Quality Gates (`quality_gates.py`)

**Pipeline:** 
```
extract → validate_source → transform → validate_output → load
```

This demonstrates production-ready patterns:
- **Two validation checkpoints**: Before and after transformation
- **Early failure detection**: Catches bad source data immediately
- **Output verification**: Ensures transformations are correct
- **Prefect Artifacts**: Rich markdown reports in UI

**Key Features:**
- ✓ Multi-stage validation
- ✓ Prefect artifacts for reporting
- ✓ Fail-fast on bad source data
- ✓ Comprehensive error handling
- ✓ Production-ready pattern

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

## Understanding the Integration

### Core Pattern: Validation as a Task

```python
from prefect import task
from quivra import validate

@task(name="validate_data")
def validate_data(config_path: str) -> dict:
    """Run Quivra validation as a Prefect task."""
    result = validate(config_path)
    
    # Fail task if validation fails
    if not result.passed:
        raise ValueError(f"Validation failed: {len(result.violations)} violations")
    
    return {"passed": True, "metrics": len(result.results)}
```

### Task Dependencies

Prefect automatically creates a dependency graph based on function parameters:

```python
@flow
def pipeline():
    extract_result = extract_data()
    transform_result = transform_data(extract_result)  # Waits for extract
    validation_result = validate_data(transform_result)  # Waits for transform
    load_data(validation_result)  # Waits for validation
```

### Error Handling

When validation fails:

```python
# Validation task raises exception
if not result.passed:
    raise ValueError("Validation failed")

# Flow execution stops
# Downstream tasks are skipped
# Error appears in Prefect UI with full context
```

## Advanced Patterns

### 1. Conditional Loading Based on Severity

```python
@task
def validate_with_warnings(config_path: str) -> dict:
    """Validate but allow warnings."""
    result = validate(config_path)
    
    critical_violations = [v for v in result.violations 
                          if v.get('severity') == 'critical']
    
    if critical_violations:
        raise ValueError(f"Critical violations: {len(critical_violations)}")
    
    return {
        "passed": len(critical_violations) == 0,
        "warnings": len(result.violations) - len(critical_violations)
    }
```

### 2. Parallel Validation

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

### 3. Retry on Transient Failures

```python
@task(name="validate_data", retries=3, retry_delay_seconds=60)
def validate_data(config_path: str) -> dict:
    """Retry validation on transient errors (e.g., network issues)."""
    return validate(config_path)
```

### 4. Validation Artifacts

```python
from prefect.artifacts import create_markdown_artifact

@task
def validate_with_artifact(config_path: str) -> dict:
    result = validate(config_path)
    
    # Create rich markdown report
    markdown = f"""# Validation Report
**Status**: {'✅ PASSED' if result.passed else '❌ FAILED'}
**Metrics**: {len(result.results)}
**Violations**: {len(result.violations)}
"""
    
    create_markdown_artifact(
        key="validation-report",
        markdown=markdown,
        description="Data quality validation results"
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

### Deploy to Self-Hosted Server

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

## Comparison with Other Orchestrators

| Feature | Prefect | Airflow | Dagster |
|---------|---------|---------|---------|
| **Paradigm** | Task-based flows | Task-based DAGs | Asset-based |
| **Python Code** | ✅ Pure Python | ⚠️ Python + YAML | ✅ Pure Python |
| **Type Safety** | ✅ Full | ❌ Minimal | ✅ Full |
| **Dynamic Workflows** | ✅ Native | ⚠️ Limited | ✅ Native |
| **Local Development** | ✅ Excellent | ⚠️ Complex | ✅ Excellent |
| **Cloud Option** | ✅ Prefect Cloud | ⚠️ MWAA/Composer | ✅ Dagster+ |
| **Async Support** | ✅ Yes | ❌ No | ⚠️ Limited |
| **Deployment** | ✅ Simple | ⚠️ Complex | ✅ Simple |

### When to Use Prefect

- ✅ Python-first development
- ✅ Need dynamic, conditional workflows
- ✅ Want simple local development
- ✅ Prefer modern async patterns
- ✅ Need easy deployment to cloud

### Prefect Advantages for Quivra

1. **Native Python**: Import Quivra like any Python library
2. **Simple integration**: Just call `validate()` in a task
3. **Rich failures**: Full validation details in error messages
4. **Artifacts**: Markdown reports with validation results
5. **Fast iteration**: Test locally, deploy to cloud seamlessly

## Configuration

### Flow Parameters

Both examples support runtime parameters:

```python
# Simple validation
from flows.simple_validation import etl_with_validation

etl_with_validation(
    source_path="custom/path.csv",
    config_path="custom/config.yaml"
)

# Quality gates
from flows.quality_gates import multi_stage_validation_pipeline

multi_stage_validation_pipeline(
    source_path="custom/customers.csv",
    source_validation_config="custom/source.yaml",
    output_validation_config="custom/output.yaml"
)
```

### Environment Variables

Set these for production deployments:

```bash
export PREFECT_API_URL="https://api.prefect.cloud/api/accounts/{account_id}/workspaces/{workspace_id}"
export PREFECT_API_KEY="your-api-key"
```

## Monitoring & Observability

### Prefect UI Features

1. **Flow Runs**: Real-time execution visualization
2. **Task Details**: Individual task logs and results
3. **Artifacts**: Validation reports as markdown
4. **Alerts**: Email/Slack notifications on failure
5. **Logs**: Searchable, structured logging

### Custom Logging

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

### Flow Fails Silently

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

### Validation Always Passes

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

### Tasks Run in Wrong Order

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

## Next Steps

1. **Customize validation configs**: Modify `config/*.yaml` for your data
2. **Add more quality gates**: Insert validation at multiple pipeline stages
3. **Deploy to cloud**: Use Prefect Cloud for production deployment
4. **Set up alerts**: Configure Slack/email notifications
5. **Monitor performance**: Track validation execution time

## Resources

- [Prefect Documentation](https://docs.prefect.io/)
- [Prefect Cloud](https://www.prefect.io/cloud/)
- [Quivra Documentation](../../../docs/)
- [Task Runners](https://docs.prefect.io/concepts/task-runners/)
- [Deployments Guide](https://docs.prefect.io/concepts/deployments/)

## See Also

- [Airflow Integration](../airflow/) - Traditional task-based orchestration
- [Dagster Integration](../dagster/) - Asset-based orchestration
- [Quivra CLI Usage](../../../docs/CLI.md)
- [Custom Metrics](../../../docs/CUSTOM_METRICS.md)
