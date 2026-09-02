# Airflow Integration Examples

This directory contains examples of integrating HeldToSpec with Apache Airflow for data quality validation in production pipelines.

## Prerequisites

- Python 3.10+
- Apache Airflow 2.5+
- HeldToSpec 0.3.x

## Installation

```bash
# Install Airflow and HeldToSpec from the repository checkout
pip install apache-airflow
pip install -e ../../..

# Or use requirements.txt
pip install -r requirements.txt
```

## Setup

### 1. Initialize Airflow

```bash
# Set Airflow home (optional - defaults to ~/airflow)
export AIRFLOW_HOME=$(pwd)

# Initialize Airflow database
airflow db migrate

# Create admin user
airflow users create \
    --username admin \
    --firstname Admin \
    --lastname User \
    --role Admin \
    --email admin@example.com \
    --password admin
```

### 2. Configure DAGs Directory

Option A: Copy DAGs to Airflow's default location:
```bash
mkdir -p ~/airflow/dags
cp dags/*.py ~/airflow/dags/
cp -r config ~/airflow/
cp -r data ~/airflow/
```

Option B: Set custom DAGs folder in `airflow.cfg`:
```ini
[core]
dags_folder = /path/to/examples/orchestration/airflow/dags
```

### 3. Start Airflow

**Standalone mode (for testing)**:
```bash
airflow standalone
```

**Production mode**:
```bash
# Terminal 1: Start scheduler
airflow scheduler

# Terminal 2: Start webserver
airflow webserver --port 8080
```

Access UI at: http://localhost:8080

## Examples

### 1. Simple Validation Gate (`validate_etl_pipeline.py`)

A basic ETL pipeline with validation between transform and load:

```
extract → transform → validate → load
```

**Key Features:**
- ✓ Fails task if validation fails
- ✓ Passes results via XCom
- ✓ Logs detailed error messages
- ✓ Integrates with Airflow alerting

**Run:**
```bash
# Test DAG (dry run)
airflow dags test validate_etl_pipeline 2024-01-01

# Trigger DAG
airflow dags trigger validate_etl_pipeline
```

**Expected Behavior:**
- Extract, transform, and validate run successfully
- If validation fails, task fails and downstream load is skipped
- Validation results are logged and pushed to XCom

### 2. Multi-Stage Validation (`data_quality_gates.py`)

Advanced pipeline with branching based on validation results:

```
extract_source → validate_source → transform → validate_output → [load | alert]
```

**Key Features:**
- ✓ Multiple validation checkpoints (source and output)
- ✓ Conditional branching (load on success, alert on failure)
- ✓ Fail-fast source validation
- ✓ XCom for metrics passing

**Run:**
```bash
# Test DAG
airflow dags test multi_stage_quality_gates 2024-01-01

# Trigger DAG
airflow dags trigger multi_stage_quality_gates
```

**Expected Behavior:**
- Source validation catches bad data early
- Output validation routes to load (success) or alert (failure)
- Both branches converge at end task

## Configuration

### Using Airflow Variables

Store config paths as Airflow Variables for easier management:

```python
from airflow.models import Variable

config_path = Variable.get("heldtospec_orders_config")
results = validate(config_path)
```

Set variable:
```bash
airflow variables set heldtospec_orders_config /path/to/orders.yaml
```

## Sample Data

The `data/` directory contains sample CSV files:

- **orders.csv**: 10 sample orders with order_id, customer_id, product, quantity, price, order_date, status
- **customers.csv**: 10 sample customers with customer_id, name, email, signup_date, country, lifetime_value

The `config/` directory contains HeldToSpec validation configs:

- **orders_validation.yaml**: Validates order completeness, uniqueness, value ranges, status values
- **customers_validation.yaml**: Validates customer completeness, email format, uniqueness

## Best Practices

### 1. Validation Placement
- Run validation **AFTER** transforms, **BEFORE** loads
- Fail fast: validate source data before expensive transforms
- Gate critical steps: validate before irreversible operations

### 2. Error Handling
- Always fail tasks on validation failures (use `raise`)
- Log detailed error messages for debugging
- Use Airflow's built-in retry mechanism for transient issues

### 3. XCom Usage
- Push validation results to XCom for downstream tasks
- Use for metrics tracking and alerting
- Keep XCom payloads small (summaries, not full DataFrames)

### 4. Configuration Management
- Store configs in version control
- Use Airflow Variables for environment-specific paths
- Reference configs by commit hash for reproducibility

### 5. Alerting
- Enable `email_on_failure` in default_args
- Integrate with Slack, PagerDuty for critical pipelines
- Include validation details in alerts (which checks failed)

### 6. Monitoring
- Set appropriate SLAs for validation tasks
- Track validation metrics over time (pass rate, error types)
- Use Airflow UI to visualize pipeline health

## Troubleshooting

### Issue: DAG not showing in Airflow UI
**Solution**: Check DAG file for syntax errors:
```bash
python dags/validate_etl_pipeline.py
```

### Issue: Validation config not found
**Solution**: Use absolute paths or ensure relative paths are correct:
```python
config_path = Path(__file__).parent.parent / "config" / "orders_validation.yaml"
# Or use absolute paths:
config_path = "/opt/airflow/config/orders_validation.yaml"
```

### Issue: Import errors for heldtospec
**Solution**: Ensure heldtospec is installed in Airflow's Python environment:
```bash
# Check installed packages
pip list | grep heldtospec

# Install the repository checkout if missing (from this example directory)
pip install -e ../../..
```

### Issue: Task fails but validation log is unclear
**Solution**: Enable debug logging:
```python
import logging

logging.getLogger("heldtospec").setLevel(logging.DEBUG)
```

### Issue: XCom not passing validation results
**Solution**: Accept Airflow's context in the callable and push a small,
JSON-serializable summary through `context["task_instance"]`. Do not push the
Polars results DataFrame itself.

## Advanced Patterns

### Dynamic Config Selection
Choose config based on execution date or other parameters:
```python
def validate_with_dynamic_config(**context):
    execution_date = context["execution_date"]
    env = "prod" if execution_date.day % 2 == 0 else "staging"
    config_path = f"config/orders_{env}.yaml"
    results = validate(config_path)
    # ...
```

### Incremental Validation
Validate only new/changed data:
```python
def validate_incremental(**context):
    # Get previous run's max timestamp
    prev_max = context["task_instance"].xcom_pull(
        task_ids="validate", key="max_timestamp", include_prior_dates=True
    )

    # Filter data and validate
    # ...
```

### Parallel Validation
Validate multiple sources in parallel:
```python
with DAG("parallel_validation", ...) as dag:
    validate_orders = PythonOperator(...)
    validate_customers = PythonOperator(...)
    validate_products = PythonOperator(...)
    
    [validate_orders, validate_customers, validate_products] >> load
```

## Next Steps

### Production Use

Wrap `heldtospec.validate(...)` in a `PythonOperator`, raise when the result does
not pass, and pass a compact serializable summary through XCom. The DAGs in
this directory demonstrate that supported integration pattern.

### Related Examples

- **Dagster Integration**: `examples/orchestration/dagster/`
- **Prefect Integration**: `examples/orchestration/prefect/`
- **dbt Integration**: `examples/integration/dbt/`

## References

- [HeldToSpec Documentation](../../../docs/)
- [HeldToSpec Python API](../../../docs/LIBRARY_USAGE.md)
- [Airflow Documentation](https://airflow.apache.org/docs/)
- [Airflow Best Practices](https://airflow.apache.org/docs/apache-airflow/stable/best-practices.html)
- [ADR 0019: Orchestrator Integration](../../../docs/ADR/0019-orchestrator-integration.md)

## Contributing

Found an issue or have an improvement? Please open an issue or PR at:
https://github.com/yzm1/heldtospec

## License

Apache 2.0 - See [LICENSE](../../../LICENSE) for details.
