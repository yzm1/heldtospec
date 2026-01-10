# Planning Document: Airflow Operator Example (Task 19.11.1)

**Task ID**: 19.11.1  
**Description**: Create Airflow operator example  
**Complexity**: Medium  
**Priority**: Should  
**Owner**: A3  

---

## Overview

Create a working example that demonstrates how to use Quivra within Apache Airflow pipelines. This will serve as:
1. **Reference implementation** for users integrating Quivra with Airflow
2. **Documentation** of best practices for orchestration
3. **Foundation** for future `quivra-airflow` package (task 11.2.2)

**Scope**: Example code and documentation, NOT a production package yet.

---

## Design Decisions

### 1. Example vs Package

**Current Task (19.11.1)**: Simple example in `examples/` directory
- Shows how to call Quivra from Airflow DAG
- Uses plain Python API (`quivra.validate()`)
- No custom operators yet
- Low maintenance burden

**Future Task (11.2.2)**: Full `quivra-airflow` package
- Custom `QuivraValidateOperator`
- XCom integration
- Sensors for validation status
- Production-ready with tests

**Decision**: Start with simple example in `examples/` (this task). Package comes later.

### 2. Integration Approach

Per ADR 0019, Quivra integrates via its Python API:

```python
from quivra import validate

results = validate("config.yaml")
if not results.passed:
    raise ValueError("Validation failed")
```

Airflow integration wraps this in a `PythonOperator` or custom operator.

### 3. Example Structure

Create: `examples/orchestration/airflow/`
```
examples/orchestration/airflow/
├── README.md                    # Setup and usage instructions
├── requirements.txt              # airflow, quivra dependencies
├── dags/
│   ├── validate_etl_pipeline.py  # Simple validation DAG
│   └── data_quality_gates.py     # Multi-stage validation DAG
├── config/
│   ├── orders_validation.yaml    # Quivra config for orders
│   └── customers_validation.yaml # Quivra config for customers
└── data/
    ├── orders.csv                # Sample data
    └── customers.csv             # Sample data
```

### 4. DAG Examples

#### Example 1: Simple Validation Gate (validate_etl_pipeline.py)
```python
from airflow import DAG
from airflow.operators.python import PythonOperator
from datetime import datetime
from quivra import validate

def validate_orders():
    """Run Quivra validation and fail task on errors."""
    results = validate("config/orders_validation.yaml")
    if not results.passed:
        failed_tasks = [t for t in results.tasks if not t.passed]
        raise ValueError(f"Validation failed: {len(failed_tasks)} tasks")
    return results

with DAG(
    "etl_with_validation",
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
) as dag:
    
    extract = PythonOperator(task_id="extract", python_callable=extract_data)
    transform = PythonOperator(task_id="transform", python_callable=transform_data)
    validate_task = PythonOperator(task_id="validate", python_callable=validate_orders)
    load = PythonOperator(task_id="load", python_callable=load_data)
    
    extract >> transform >> validate_task >> load
```

#### Example 2: Multi-Stage Validation (data_quality_gates.py)
```python
from airflow import DAG
from airflow.operators.python import PythonOperator, BranchPythonOperator
from datetime import datetime
from quivra import validate

def validate_source_data():
    """Validate raw data before processing."""
    results = validate("config/customers_validation.yaml")
    if not results.passed:
        raise ValueError("Source validation failed")

def validate_transformed_data():
    """Validate transformed data before loading."""
    results = validate("config/orders_validation.yaml")
    return "load_to_warehouse" if results.passed else "send_alert"

with DAG(
    "multi_stage_quality_gates",
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
) as dag:
    
    validate_source = PythonOperator(
        task_id="validate_source",
        python_callable=validate_source_data
    )
    
    transform = PythonOperator(task_id="transform", python_callable=transform_data)
    
    validate_output = BranchPythonOperator(
        task_id="validate_output",
        python_callable=validate_transformed_data
    )
    
    load = PythonOperator(task_id="load_to_warehouse", python_callable=load_data)
    alert = PythonOperator(task_id="send_alert", python_callable=send_alert)
    
    validate_source >> transform >> validate_output >> [load, alert]
```

### 5. Key Features to Demonstrate

1. **Basic validation gate**: Fail task if validation fails
2. **XCom usage**: Pass validation results between tasks
3. **Conditional branching**: Route based on validation results
4. **Error handling**: Graceful failure with informative messages
5. **Config management**: Use Airflow Variables or Connections for config paths
6. **Retry logic**: Demonstrate how to handle transient failures

---

## Implementation Plan

### Phase 1: Directory Structure
1. Create `examples/orchestration/airflow/` directory
2. Add subdirectories: `dags/`, `config/`, `data/`

### Phase 2: Sample Data and Configs
1. Create `data/orders.csv` (sample 100 rows)
2. Create `data/customers.csv` (sample 100 rows)
3. Create `config/orders_validation.yaml` (basic checks)
4. Create `config/customers_validation.yaml` (basic checks)

### Phase 3: DAG Implementations
1. `dags/validate_etl_pipeline.py` - Simple validation gate
2. `dags/data_quality_gates.py` - Multi-stage validation with branching

### Phase 4: Documentation
1. `README.md` with:
   - Prerequisites (Airflow installation)
   - Setup instructions
   - How to run the examples
   - Explanation of each DAG
   - Common patterns and best practices
2. `requirements.txt` with pinned versions

### Phase 5: Testing
1. Test DAGs locally using Airflow standalone
2. Verify validation failures are caught correctly
3. Ensure documentation is clear and accurate

---

## Sample Code Snippets

### validate_etl_pipeline.py (Complete)

```python
"""
Simple ETL pipeline with Quivra validation gate.

This DAG demonstrates basic integration: run Quivra validation
and fail the task if validation fails.
"""
from airflow import DAG
from airflow.operators.python import PythonOperator
from datetime import datetime, timedelta
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


def extract_data():
    """Simulate data extraction."""
    logger.info("Extracting data from source...")
    # In real scenario: read from DB, API, etc.
    return {"status": "success", "rows": 1000}


def transform_data():
    """Simulate data transformation."""
    logger.info("Transforming data...")
    # In real scenario: apply business logic
    return {"status": "success"}


def validate_orders(**context):
    """Run Quivra validation on orders data."""
    from quivra import validate
    
    config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
    logger.info(f"Running validation with config: {config_path}")
    
    try:
        results = validate(str(config_path))
        
        # Log validation summary
        logger.info(f"Validation complete: {results.passed}")
        logger.info(f"Total tasks: {len(results.tasks)}")
        logger.info(f"Passed: {sum(1 for t in results.tasks if t.passed)}")
        logger.info(f"Failed: {sum(1 for t in results.tasks if not t.passed)}")
        
        # Push results to XCom for downstream tasks
        context["task_instance"].xcom_push(
            key="validation_results",
            value={
                "passed": results.passed,
                "total_tasks": len(results.tasks),
                "failed_tasks": [t.name for t in results.tasks if not t.passed]
            }
        )
        
        # Fail task if validation failed
        if not results.passed:
            failed_tasks = [t for t in results.tasks if not t.passed]
            error_msg = f"Validation failed: {len(failed_tasks)} tasks failed"
            logger.error(error_msg)
            for task in failed_tasks:
                logger.error(f"  - {task.name}: {task.error}")
            raise ValueError(error_msg)
            
        return "success"
        
    except Exception as e:
        logger.error(f"Validation error: {str(e)}")
        raise


def load_data(**context):
    """Simulate data loading."""
    # Get validation results from XCom
    validation_results = context["task_instance"].xcom_pull(
        task_ids="validate",
        key="validation_results"
    )
    logger.info(f"Loading validated data: {validation_results}")
    # In real scenario: write to warehouse
    return {"status": "success"}


default_args = {
    "owner": "data_team",
    "depends_on_past": False,
    "email_on_failure": True,
    "email_on_retry": False,
    "retries": 1,
    "retry_delay": timedelta(minutes=5),
}

with DAG(
    "validate_etl_pipeline",
    default_args=default_args,
    description="ETL pipeline with Quivra validation gate",
    schedule_interval="@daily",
    start_date=datetime(2024, 1, 1),
    catchup=False,
    tags=["data-quality", "quivra"],
) as dag:
    
    extract = PythonOperator(
        task_id="extract",
        python_callable=extract_data,
    )
    
    transform = PythonOperator(
        task_id="transform",
        python_callable=transform_data,
    )
    
    validate = PythonOperator(
        task_id="validate",
        python_callable=validate_orders,
        provide_context=True,
    )
    
    load = PythonOperator(
        task_id="load",
        python_callable=load_data,
        provide_context=True,
    )
    
    extract >> transform >> validate >> load
```

### README.md Template

```markdown
# Airflow Integration Examples

This directory contains examples of integrating Quivra with Apache Airflow for data quality validation in production pipelines.

## Prerequisites

- Python 3.10+
- Apache Airflow 2.5+
- Quivra (latest version)

## Installation

```bash
# Install Airflow and Quivra
pip install apache-airflow==2.9.0
pip install quivra

# Or use requirements.txt
pip install -r requirements.txt
```

## Setup

1. Initialize Airflow database:
```bash
airflow db migrate
```

2. Create Airflow user:
```bash
airflow users create \
    --username admin \
    --firstname Admin \
    --lastname User \
    --role Admin \
    --email admin@example.com
```

3. Set AIRFLOW_HOME to this directory:
```bash
export AIRFLOW_HOME=$(pwd)
```

4. Copy DAGs to Airflow DAGs folder:
```bash
mkdir -p ~/airflow/dags
cp dags/*.py ~/airflow/dags/
```

## Examples

### 1. Simple Validation Gate (`validate_etl_pipeline.py`)

A basic ETL pipeline with validation between transform and load:

```
extract → transform → validate → load
```

Key features:
- Fails task if validation fails
- Passes results via XCom
- Logs detailed error messages

Run:
```bash
airflow dags test validate_etl_pipeline 2024-01-01
```

### 2. Multi-Stage Validation (`data_quality_gates.py`)

Advanced pipeline with branching based on validation results:

```
validate_source → transform → validate_output → [load | alert]
```

Key features:
- Multiple validation checkpoints
- Conditional branching
- Alert on failure

Run:
```bash
airflow dags test data_quality_gates 2024-01-01
```

## Configuration

### Using Airflow Variables

Store config paths as Airflow Variables:

```python
from airflow.models import Variable

config_path = Variable.get("quivra_orders_config")
results = validate(config_path)
```

Set variable:
```bash
airflow variables set quivra_orders_config /path/to/orders.yaml
```

### Using Airflow Connections

For remote configs (S3, HTTP), use Connections:

```python
from airflow.hooks.base import BaseHook

conn = BaseHook.get_connection("quivra_config_s3")
config_url = f"s3://{conn.extra_dejson['bucket']}/config.yaml"
results = validate(config_url)
```

## Best Practices

1. **Validation Placement**: Run validation AFTER transforms, BEFORE loads
2. **Error Handling**: Always fail tasks on validation failures
3. **XCom Usage**: Pass results to downstream tasks for metrics tracking
4. **Retries**: Set retries=1 for transient issues (network, DB locks)
5. **Alerting**: Use `email_on_failure` or custom alerting operators
6. **Config Versioning**: Store configs in version control, reference by commit

## Troubleshooting

**Issue**: DAG not showing in Airflow UI  
**Solution**: Check DAG file for syntax errors: `python dags/validate_etl_pipeline.py`

**Issue**: Validation config not found  
**Solution**: Use absolute paths or Airflow Variables for config paths

**Issue**: Import errors for quivra  
**Solution**: Ensure quivra is installed in Airflow's Python environment

## Next Steps

For production use, consider the `quivra-airflow` package (coming soon) which provides:
- Custom `QuivraValidateOperator`
- Sensors for validation status
- Built-in XCom integration
- Better error messages

## References

- [Quivra Documentation](../../docs/)
- [Airflow Documentation](https://airflow.apache.org/docs/)
- [ADR 0019: Orchestrator Integration](../../docs/ADR/0019-orchestrator-integration.md)
```

---

## Testing Strategy

### Local Testing

1. **Airflow Standalone**: Test DAGs using `airflow standalone`
2. **DAG Validation**: Run `python dags/validate_etl_pipeline.py` to check syntax
3. **Dry Run**: Use `airflow dags test` to run without scheduling

### Test Cases

1. **Happy path**: All validations pass, load succeeds
2. **Validation failure**: Orders validation fails, task fails
3. **XCom passing**: Downstream task receives validation results
4. **Branching logic**: Conditional routing based on validation
5. **Config not found**: Graceful error when config path is invalid

---

## Success Criteria

- ✓ Directory structure created with all files
- ✓ Two working DAG examples (simple and multi-stage)
- ✓ Sample data and config files included
- ✓ Comprehensive README with setup instructions
- ✓ Examples demonstrate key patterns (XCom, branching, error handling)
- ✓ Code is well-commented and follows Airflow best practices
- ✓ Tested locally using Airflow standalone

---

## Future Enhancements

1. **quivra-airflow package** (task 11.2.2):
   - Custom `QuivraValidateOperator`
   - `QuivraValidationSensor`
   - Built-in XCom and logging integration

2. **Additional examples**:
   - Incremental validation (compare current vs previous run)
   - Cross-dataset validation (join multiple sources)
   - Parameterized configs (use Jinja templating)

3. **Monitoring integration**:
   - Push metrics to Prometheus
   - Send alerts to Slack/PagerDuty
   - Dashboard with validation trends

---

## Related Tasks

- 11.2.2: Create `quivra-airflow` package (Future)
- 11.2.5: Document orchestrator integration patterns (Future)
- 19.11.2: Create Dagster asset integration example (Parallel)
- 19.11.3: Create Prefect task wrapper example (Parallel)

---

## References

- ADR 0019: Orchestrator Integration Approach
- ADR 0011: Project Non-Goals (we don't do scheduling)
- [Airflow Best Practices](https://airflow.apache.org/docs/apache-airflow/stable/best-practices.html)
- [Quivra Python API](../../docs/LIBRARY_USAGE.md)

---

## Estimated Effort

- Directory setup: 10 minutes
- Sample data/configs: 20 minutes
- DAG 1 (simple): 30 minutes
- DAG 2 (multi-stage): 30 minutes
- README documentation: 40 minutes
- Testing: 30 minutes
- Total: ~2.5-3 hours

---

*Planning document created by A3 on 2025-01-27*
