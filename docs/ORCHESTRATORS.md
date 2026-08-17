# Orchestrator Integration Patterns

This guide documents integration patterns for using Quivra with popular workflow orchestrators. Quivra's clean Python API makes it easy to embed data quality checks into your existing pipelines.

## Table of Contents

1. [Core API](#core-api)
2. [Apache Airflow](#apache-airflow)
3. [Dagster](#dagster)
4. [Prefect](#prefect)
5. [General Integration Patterns](#general-integration-patterns)
6. [Error Handling](#error-handling)
7. [Best Practices](#best-practices)

---

## Core API

Quivra provides a simple Python API for programmatic validation:

```python
import quivra

# Run validation from a config file
result = quivra.validate("path/to/config.yaml")

# Check if all validations passed
if result.passed:
    print("All quality checks passed!")
else:
    for violation in result.violations:
        print(f"{violation['metric']} on {violation['column']}: "
              f"value {violation['value']} violated {violation['threshold_type']} "
              f"threshold {violation['threshold']}")
```

The `validate()` function returns a `ValidationResult` with:
- `passed`: Boolean indicating if all checks passed
- `violations`: List of threshold violation dictionaries
- `metrics_df`: DataFrame with all computed metrics
- `summary`: High-level summary statistics

---

## Apache Airflow

### Pattern 1: PythonOperator

The simplest integration uses Airflow's `PythonOperator`:

```python
from airflow import DAG
from airflow.operators.python import PythonOperator
from datetime import datetime
import quivra

def validate_data(**context):
    """Run Quivra validation and fail task on violations."""
    result = quivra.validate("/path/to/config.yaml")
    
    if not result.passed:
        violations = result.violations
        raise ValueError(
            f"Data quality check failed with {len(violations)} violations:\n"
            + "\n".join(
                f"  - {v['metric']} on {v['column']}: {v['value']}"
                for v in violations[:5]
            )
        )
    
    return {"metrics_count": len(result.metrics_df)}

with DAG(
    "data_quality_check",
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
) as dag:
    
    validate_task = PythonOperator(
        task_id="validate_with_quivra",
        python_callable=validate_data,
    )
```

### Pattern 2: BranchPythonOperator for Conditional Flows

Use branching to handle quality issues without failing the pipeline:

```python
from airflow.operators.python import BranchPythonOperator
from airflow.operators.empty import EmptyOperator

def check_quality(**context):
    """Branch based on data quality."""
    result = quivra.validate("/path/to/config.yaml")
    
    # Push violations to XCom for downstream tasks
    context["ti"].xcom_push(key="violations", value=result.violations)
    context["ti"].xcom_push(key="passed", value=result.passed)
    
    if result.passed:
        return "proceed_to_processing"
    else:
        return "handle_quality_issues"

with DAG("quality_branching", ...) as dag:
    
    check = BranchPythonOperator(
        task_id="check_data_quality",
        python_callable=check_quality,
    )
    
    proceed = EmptyOperator(task_id="proceed_to_processing")
    handle_issues = EmptyOperator(task_id="handle_quality_issues")
    
    check >> [proceed, handle_issues]
```

### Pattern 3: Dynamic Configuration from Airflow Variables

```python
from airflow.models import Variable
import quivra

def validate_with_dynamic_config(**context):
    """Use Airflow Variables for dynamic thresholds."""
    # Override thresholds at runtime
    max_null_rate = float(Variable.get("max_null_rate", default_var="0.05"))
    
    result = quivra.validate(
        config="/path/to/base_config.yaml",
        # Future: support threshold overrides via API
    )
    
    return result.passed
```

---

## Dagster

### Pattern 1: Asset-Based Validation

Dagster's asset model works well with Quivra for data quality gates:

```python
from dagster import asset, AssetIn, Output, MetadataValue
import quivra
import pandas as pd

@asset
def raw_orders() -> pd.DataFrame:
    """Load raw order data."""
    return pd.read_parquet("s3://bucket/orders.parquet")

@asset(ins={"orders": AssetIn("raw_orders")})
def validated_orders(orders: pd.DataFrame) -> Output[pd.DataFrame]:
    """Validate orders data quality before downstream use."""
    # Write temp file for Quivra (or use DataFrame source)
    orders.to_parquet("/tmp/orders_for_validation.parquet")
    
    result = quivra.validate("configs/orders_quality.yaml")
    
    if not result.passed:
        raise Exception(
            f"Quality validation failed: {len(result.violations)} violations"
        )
    
    return Output(
        orders,
        metadata={
            "quality_passed": MetadataValue.bool(True),
            "metrics_count": len(result.metrics_df),
            "row_count": len(orders),
        }
    )
```

### Pattern 2: Quivra as a Dagster Resource

```python
from dagster import resource, op, job, In, Out
import quivra

@resource
def quivra_resource(context):
    """Dagster resource for Quivra validation."""
    class QuivraClient:
        def validate(self, config_path: str):
            return quivra.validate(config_path)
        
        def validate_and_assert(self, config_path: str):
            result = quivra.validate(config_path)
            if not result.passed:
                raise ValueError(
                    f"Validation failed: {len(result.violations)} violations"
                )
            return result
    
    return QuivraClient()

@op(required_resource_keys={"quivra"})
def validate_data_op(context):
    """Op that uses Quivra resource."""
    result = context.resources.quivra.validate_and_assert(
        "configs/my_validation.yaml"
    )
    context.log.info(f"Validation passed with {len(result.metrics_df)} metrics")
    return result.passed

@job(resource_defs={"quivra": quivra_resource})
def quality_check_job():
    validate_data_op()
```

### Pattern 3: Freshness Checks with Quivra

```python
from dagster import asset, FreshnessPolicy
import quivra

@asset(
    freshness_policy=FreshnessPolicy(maximum_lag_minutes=60),
)
def quality_monitored_data():
    """Asset with freshness monitoring and quality validation."""
    result = quivra.validate("configs/monitored_data.yaml")
    
    # Log metrics for observability
    for _, row in result.metrics_df.iterrows():
        print(f"Metric {row['metric']}: {row['value']}")
    
    if not result.passed:
        raise Exception("Quality check failed")
    
    return result.metrics_df
```

---

## Prefect

### Pattern 1: Task-Based Validation

```python
from prefect import flow, task
import quivra

@task(name="validate_data_quality")
def validate_quality(config_path: str) -> dict:
    """Prefect task for Quivra validation."""
    result = quivra.validate(config_path)
    
    return {
        "passed": result.passed,
        "violation_count": len(result.violations),
        "metrics_count": len(result.metrics_df),
        "violations": result.violations,
    }

@task(name="process_data")
def process_data(quality_result: dict):
    """Process data only if quality passed."""
    if not quality_result["passed"]:
        raise ValueError(
            f"Cannot process: {quality_result['violation_count']} quality violations"
        )
    
    # ... processing logic ...
    return "processed"

@flow(name="data_pipeline_with_quality")
def data_pipeline(config_path: str = "quivra.yaml"):
    """Flow with data quality gate."""
    quality_result = validate_quality(config_path)
    
    if quality_result["passed"]:
        process_data(quality_result)
    else:
        # Log violations but don't fail the flow
        print(f"Skipping processing due to {quality_result['violation_count']} violations")
        for v in quality_result["violations"]:
            print(f"  - {v['metric']}: {v['value']}")
```

### Pattern 2: Retries on Transient Failures

```python
from prefect import task
from prefect.tasks import task_input_hash
import quivra

@task(
    retries=3,
    retry_delay_seconds=60,
    cache_key_fn=task_input_hash,
    cache_expiration=timedelta(hours=1),
)
def validate_with_retry(config_path: str) -> bool:
    """Retry validation on transient failures."""
    try:
        result = quivra.validate(config_path)
        return result.passed
    except ConnectionError:
        # Retry on connection issues (e.g., S3 timeout)
        raise
    except quivra.ConfigError:
        # Don't retry on config errors
        raise
```

### Pattern 3: Concurrent Validations

```python
from prefect import flow, task
import quivra

@task
def validate_source(source_config: str) -> dict:
    """Validate a single data source."""
    result = quivra.validate(source_config)
    return {"config": source_config, "passed": result.passed}

@flow
def validate_all_sources():
    """Validate multiple sources concurrently."""
    configs = [
        "configs/orders.yaml",
        "configs/customers.yaml",
        "configs/products.yaml",
    ]
    
    # Run validations concurrently
    futures = [validate_source.submit(c) for c in configs]
    results = [f.result() for f in futures]
    
    # Aggregate results
    failed = [r for r in results if not r["passed"]]
    if failed:
        raise ValueError(f"{len(failed)} sources failed validation")
    
    return {"total": len(configs), "passed": len(configs) - len(failed)}
```

---

## General Integration Patterns

### Pattern: Quality Gate with Configurable Severity

```python
import quivra

def quality_gate(
    config_path: str,
    fail_on_violation: bool = True,
    warning_threshold: int = 0,
) -> dict:
    """
    Generic quality gate for any orchestrator.
    
    Args:
        config_path: Path to Quivra config
        fail_on_violation: Raise exception on any violation
        warning_threshold: Number of violations before warning
    
    Returns:
        Quality assessment dict
    """
    result = quivra.validate(config_path)
    
    assessment = {
        "passed": result.passed,
        "violation_count": len(result.violations),
        "violations": result.violations,
        "metrics": result.metrics_df.to_dict(orient="records"),
    }
    
    if not result.passed:
        if fail_on_violation:
            raise ValueError(
                f"Quality gate failed: {len(result.violations)} violations"
            )
        elif len(result.violations) > warning_threshold:
            print(f"WARNING: {len(result.violations)} violations detected")
    
    return assessment
```

### Pattern: Parameterized Configs at Runtime

```python
import quivra
from pathlib import Path
import yaml
import tempfile

def validate_with_overrides(
    base_config: str,
    threshold_overrides: dict = None,
    source_overrides: dict = None,
) -> dict:
    """
    Run validation with runtime config overrides.
    
    Args:
        base_config: Path to base Quivra config
        threshold_overrides: Dict of metric -> threshold overrides
        source_overrides: Dict of source parameter overrides
    
    Returns:
        Validation result dict
    """
    # Load base config
    with open(base_config) as f:
        config = yaml.safe_load(f)
    
    # Apply overrides
    if threshold_overrides:
        for metric, threshold in threshold_overrides.items():
            if "checks" in config:
                config["checks"][metric] = threshold
    
    if source_overrides:
        for key, value in source_overrides.items():
            if "sources" in config:
                for source in config["sources"]:
                    if key in source:
                        source[key] = value
    
    # Write temp config and validate
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        yaml.dump(config, f)
        temp_path = f.name
    
    try:
        result = quivra.validate(temp_path)
        return {
            "passed": result.passed,
            "violations": result.violations,
        }
    finally:
        Path(temp_path).unlink()
```

---

## Error Handling

### Catching Specific Errors

```python
from quivra import validate
from quivra.errors import ConfigError, DataSourceNotFoundError, QuivraError

def safe_validate(config_path: str) -> dict:
    """Validate with comprehensive error handling."""
    try:
        result = validate(config_path)
        return {"status": "success", "passed": result.passed}
    
    except ConfigError as e:
        # Invalid configuration - likely a user error
        return {"status": "config_error", "message": str(e)}
    
    except SourceNotFoundError as e:
        # Data source not accessible
        return {"status": "source_error", "message": str(e)}
    
    except QuivraError as e:
        # Other Quivra-specific errors
        return {"status": "quivra_error", "message": str(e)}
    
    except Exception as e:
        # Unexpected errors
        return {"status": "unexpected_error", "message": str(e)}
```

### Timeout Handling

```python
from quivra import validate
from quivra.timeout import TimeoutContext, TimeoutExpiredError
import signal

def validate_with_timeout(config_path: str, timeout_seconds: int = 300):
    """Run validation with a timeout."""
    try:
        with TimeoutContext(seconds=timeout_seconds):
            return validate(config_path)
    except TimeoutError:
        raise RuntimeError(
            f"Validation timed out after {timeout_seconds}s"
        )
```

---

## Best Practices

### 1. Fail Fast, Log Details

```python
def validate_and_log(config: str, logger):
    """Best practice: log details before failing."""
    result = quivra.validate(config)
    
    # Always log summary
    logger.info(f"Validated {len(result.metrics_df)} metrics")
    
    if result.passed:
        logger.info("All quality checks passed")
    else:
        # Log each violation before failing
        for v in result.violations:
            logger.warning(
                f"Violation: {v['metric']} on column '{v['column']}' "
                f"has value {v['value']} which violates "
                f"{v['threshold_type']} threshold {v['threshold']}"
            )
        raise ValueError(f"{len(result.violations)} quality violations detected")
    
    return result
```

### 2. Store Metrics for Trending

```python
def validate_and_store_metrics(config: str, run_id: str, db_conn):
    """Store metrics for historical trending."""
    result = quivra.validate(config)
    
    # Store each metric with timestamp
    for _, row in result.metrics_df.iterrows():
        db_conn.execute(
            """
            INSERT INTO quality_metrics (run_id, timestamp, metric, column, value)
            VALUES (?, datetime('now'), ?, ?, ?)
            """,
            (run_id, row["metric"], row.get("column"), row["value"])
        )
    
    return result
```

### 3. Separate Config per Environment

```
configs/
├── base.yaml           # Shared metrics and sources
├── dev.yaml            # Relaxed thresholds for dev
├── staging.yaml        # Stricter thresholds for staging
└── prod.yaml           # Production thresholds (strictest)
```

```python
import os
import quivra

def validate_for_env():
    """Select config based on environment."""
    env = os.getenv("ENVIRONMENT", "dev")
    config_path = f"configs/{env}.yaml"
    return quivra.validate(config_path)
```

### 4. Use Exit Codes for CI/CD

```python
import sys
import quivra

def main():
    result = quivra.validate("quivra.yaml")
    
    # Exit with appropriate code for CI/CD
    if result.passed:
        sys.exit(0)  # Success
    else:
        print(f"FAILED: {len(result.violations)} violations", file=sys.stderr)
        sys.exit(1)  # Failure

if __name__ == "__main__":
    main()
```

---

## Future: Dedicated Orchestrator Packages

We plan to release dedicated integration packages for each major orchestrator:

| Package | Status | Features |
|---------|--------|----------|
| `quivra-airflow` | Planned | `QuivraValidateOperator`, sensors, XCom integration |
| `quivra-dagster` | Planned | `@quivra_asset`, resources, type loaders |
| `quivra-prefect` | Planned | `@quivra_task`, result handlers, notifications |

Until these packages are released, the patterns documented above provide full functionality using each orchestrator's native Python capabilities.

---

## See Also

- [Library Usage Guide](LIBRARY_USAGE.md) - Detailed Python API documentation
- [Configuration Reference](CONFIG_REFERENCE.md) - Config file syntax
- [Deployment Guide](DEPLOYMENT.md) - Production deployment patterns
