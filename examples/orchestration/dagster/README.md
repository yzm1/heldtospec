# Dagster Integration Examples

This directory contains examples of integrating Quivra with Dagster for data quality validation in modern data pipelines.

## Overview

[Dagster](https://dagster.io/) is a data orchestrator for building, testing, and monitoring data pipelines. Unlike traditional task-based orchestrators (like Airflow), Dagster uses an **asset-based** approach where you define and manage data assets rather than tasks.

These examples demonstrate how to use Quivra for data quality validation within Dagster pipelines, following Dagster's asset-oriented patterns.

## Prerequisites

- Python 3.10+
- Dagster 1.5+
- Quivra 0.3.0+

## Installation

### Option 1: Install from requirements.txt

```bash
cd examples/orchestration/dagster
pip install -r requirements.txt

# Install Quivra from repository root (for local development)
pip install -e ../../..
```

### Option 2: Install dependencies individually

```bash
pip install dagster==1.6.0 dagster-webserver==1.6.0
pip install quivra>=0.3.0
```

## Running the Examples

### Launch Dagster UI

```bash
cd examples/orchestration/dagster
dagster dev
```

This will:
1. Start the Dagster web server
2. Load all assets from the repository
3. Open the UI at http://localhost:3000

### Materialize Assets

In the Dagster UI:
1. Navigate to **Assets** tab
2. Select an asset (e.g., `processed_orders`)
3. Click **Materialize**
4. Watch the execution in real-time

Dagster will automatically materialize all upstream dependencies in the correct order.

## Examples

### 1. Simple Validation (`simple_validation.py`)

**Pipeline:** `raw_orders` → `validated_orders` → `processed_orders`

This demonstrates the basic pattern:
- **raw_orders**: Source data asset
- **validated_orders**: Runs Quivra validation; fails if checks don't pass
- **processed_orders**: Only materializes if validation passed

**Key Features:**
- Basic asset dependencies
- Validation as a quality gate
- Failure prevents downstream execution
- Metadata attached to assets

**Try it:**
```bash
# In Dagster UI, materialize processed_orders
# It will automatically run raw_orders and validated_orders first
```

### 2. Quality Gates (`quality_gates.py`)

**Pipeline:** 
```
raw_customers → source_validated_customers → transformed_customers 
              → output_validated_customers → loaded_customers
```

This demonstrates advanced patterns:
- **Two validation checkpoints**: Source and output validation
- **Multi-stage pipeline**: Extract → Validate → Transform → Validate → Load
- **Fail-fast**: Bad source data stops pipeline immediately
- **Output verification**: Transformed data checked before loading

**Key Features:**
- Multiple quality gates in one pipeline
- Validation before and after transformation
- Comprehensive logging and metadata
- Production-ready pattern

**Try it:**
```bash
# In Dagster UI, materialize loaded_customers
# Watch all five stages execute with validation gates
```

## Understanding the Integration

### Dagster's Asset-Based Approach

Unlike Airflow's task-based DAGs, Dagster focuses on **data assets**:

```python
@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    """Validate orders data using Quivra."""
    from quivra import validate
    
    results = validate("config/orders_validation.yaml")
    
    if not results.passed:
        raise ValueError("Validation failed")
    
    return {"status": "validated"}
```

### Key Differences from Airflow

| Aspect | Airflow | Dagster |
|--------|---------|---------|
| Primary Unit | Task | Asset |
| Dependencies | Task → Task | Asset → Asset (via parameters) |
| Failure Handling | Task fails, DAG stops | Asset fails, dependents skip |
| Results | XCom | Asset return values |
| UI Focus | Task logs | Asset metadata + lineage |
| Paradigm | "Do this, then that" | "These data assets depend on those" |

### Why Use Quivra with Dagster?

1. **Asset-level quality**: Each asset can have its own validation
2. **Fail-fast**: Validation failures prevent downstream execution
3. **Metadata-rich**: Validation results appear in Dagster UI
4. **Declarative**: Assets declare their quality requirements
5. **Composable**: Validation assets compose with other assets

## Configuration

### Validation Configs

The examples use YAML configs in the `config/` directory:

- `orders_validation.yaml`: Validates order data
- `customers_validation.yaml`: Validates customer data

These configs define:
- Data sources (CSV files in `data/` directory)
- Validation tasks (completeness, distribution, etc.)
- Thresholds and rules

### Customization

To adapt for your pipeline:

1. **Update data sources** in config YAMLs:
   ```yaml
   sources:
     my_data:
       path: /path/to/your/data.parquet
       format: parquet
   ```

2. **Modify validation tasks**:
   ```yaml
   tasks:
     - type: completeness
       scope: my_data
       columns: [customer_id, order_date]
       threshold: 0.99
   ```

3. **Adjust asset logic** in Python files:
   ```python
   config_path = "/path/to/your/config.yaml"
   results = validate(config_path)
   ```

## Patterns and Best Practices

### Pattern 1: Validation as Dependency

Use validation as a separate asset that gates downstream processing:

```python
@asset
def validated_data(raw_data: dict) -> dict:
    results = validate("config.yaml")
    if not results.passed:
        raise ValueError("Validation failed")
    return {"status": "validated"}

@asset
def processed_data(validated_data: dict) -> dict:
    # This only runs if validation passed
    return process(validated_data)
```

### Pattern 2: Validation within Asset

Validate inside an asset's logic:

```python
@asset
def quality_checked_data(context: AssetExecutionContext) -> dict:
    # Load data
    data = load_data()
    
    # Validate
    results = validate("config.yaml")
    if not results.passed:
        raise ValueError("Quality checks failed")
    
    # Process and return
    return process(data)
```

### Pattern 3: Multiple Quality Gates

Use multiple validation checkpoints:

```python
# Gate 1: Source validation
@asset
def source_validated(raw: dict) -> dict:
    results = validate("source_config.yaml")
    if not results.passed:
        raise ValueError("Source validation failed")
    return {"status": "source_ok"}

# Gate 2: Output validation
@asset
def output_validated(transformed: dict) -> dict:
    results = validate("output_config.yaml")
    if not results.passed:
        raise ValueError("Output validation failed")
    return {"status": "output_ok"}
```

### Metadata Best Practices

Attach validation results as metadata for visibility:

```python
from dagster import MetadataValue

@asset
def validated_data(context: AssetExecutionContext) -> dict:
    results = validate("config.yaml")
    
    context.add_output_metadata({
        "validation_passed": results.passed,
        "total_tasks": len(results.tasks),
        "passed_tasks": sum(1 for t in results.tasks if t.passed),
        "failed_tasks": sum(1 for t in results.tasks if not t.passed),
    })
    
    if not results.passed:
        raise ValueError("Validation failed")
    
    return {"status": "validated"}
```

### Logging Best Practices

Use Dagster's context logger (appears in UI):

```python
@asset
def validated_data(context: AssetExecutionContext) -> dict:
    context.log.info("Starting validation...")  # ✓ Good
    # print("Starting validation...")           # ✗ Bad (won't show in UI)
    
    results = validate("config.yaml")
    
    for task in results.tasks:
        status = "✓" if task.passed else "✗"
        context.log.info(f"{status} {task.name}")
    
    return {"status": "validated"}
```

## Testing Failure Scenarios

### Test 1: Validation Failure

Modify a validation config to fail:

```yaml
tasks:
  - type: completeness
    scope: orders
    columns: [order_id]
    threshold: 1.0  # Set to 100% - will likely fail
```

Materialize the asset and observe:
- Validation asset fails
- Downstream assets are skipped (shown in gray in UI)
- Error details in logs

### Test 2: Missing Data

Point a config to a non-existent file:

```yaml
sources:
  my_data:
    path: /nonexistent/file.csv
```

Observe how the error is handled and logged.

## Comparison with Airflow Integration

Both Airflow and Dagster examples use the same underlying Quivra API:

```python
from quivra import validate
results = validate("config.yaml")
```

The difference is in orchestration patterns:

### Airflow (Task-Based)
```python
def validate_orders(**context):
    results = validate("config.yaml")
    context["task_instance"].xcom_push("results", results.to_dict())
    if not results.passed:
        raise ValueError("Validation failed")

validate_task = PythonOperator(
    task_id="validate",
    python_callable=validate_orders,
)
```

### Dagster (Asset-Based)
```python
@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    results = validate("config.yaml")
    context.add_output_metadata({"passed": results.passed})
    if not results.passed:
        raise ValueError("Validation failed")
    return {"status": "validated"}
```

**Choose Airflow if:** You need task-based workflows, complex branching, or extensive operator ecosystem.

**Choose Dagster if:** You want asset-centric pipelines, strong typing, or built-in data lineage.

## Troubleshooting

### Issue: Assets not appearing in UI

**Solution:**
```bash
# Ensure you're in the correct directory
cd examples/orchestration/dagster

# Restart Dagster
dagster dev
```

### Issue: Import errors

**Solution:**
```bash
# Ensure Quivra is installed
pip install -e ../../..  # From repository root

# Or install from PyPI
pip install quivra>=0.3.0
```

### Issue: Config files not found

**Solution:**
The code uses relative paths. Ensure you run `dagster dev` from the `dagster/` directory:
```bash
cd examples/orchestration/dagster
dagster dev
```

### Issue: Validation always passes (or fails)

**Solution:**
Check the sample data in `data/` and validation config in `config/`. The examples use simple CSV files that should pass basic validation. Modify configs to test failure scenarios.

## Directory Structure

```
dagster/
├── README.md                           # This file
├── requirements.txt                    # Python dependencies
├── repository.py                       # Dagster repository definition
├── assets/
│   ├── __init__.py                    # Asset exports
│   ├── simple_validation.py           # Basic validation example
│   └── quality_gates.py               # Multi-stage validation example
├── config/
│   ├── orders_validation.yaml         # Orders validation config
│   └── customers_validation.yaml      # Customers validation config
└── data/
    ├── orders.csv                     # Sample orders data
    └── customers.csv                  # Sample customers data
```

## Next Steps

### For Production Use

1. **Replace sample data**: Point configs to your actual data sources
2. **Customize validation**: Add tasks specific to your data quality requirements
3. **Add scheduling**: Use Dagster schedules for automated runs
4. **Integrate sensors**: React to upstream data changes
5. **Add asset checks**: Use Dagster 1.5+ asset checks feature

### Exploring Dagster Features

1. **Asset groups**: Organize assets into logical groups
2. **Partitioned assets**: Handle time-series or sharded data
3. **Resources**: Configure connections and configs
4. **Sensors**: Trigger pipelines on events
5. **Schedules**: Automate pipeline runs

### Related Documentation

- **Airflow Integration**: `../airflow/README.md`
- **Quivra Configuration**: `../../../docs/CONFIG_REFERENCE_V2.md`
- **Custom Metrics**: `../../../docs/CUSTOM_METRICS.md`
- **Quivra CLI**: `../../../docs/CLI.md`

### Future: quivra-dagster Package

The examples use direct API calls to `quivra.validate()`. In the future, a separate `quivra-dagster` package will provide:

- `@quivra_asset` decorator for automatic validation
- `quivra_resource` for configuration management
- Asset checks integration
- Pre-built asset factories

See [ADR-0019](../../../docs/ADR/0019-orchestrator-integration.md) for details.

## References

- **Dagster Docs**: https://docs.dagster.io/
- **Software-Defined Assets**: https://docs.dagster.io/concepts/assets/software-defined-assets
- **Asset Checks**: https://docs.dagster.io/concepts/assets/asset-checks
- **Quivra GitHub**: https://github.com/yzm1/quivra
- **Task Tracker**: `../../../docs/TASK_TRACKER.md` (Task 19.11.2)

## License

Same as Quivra main project. See `../../../LICENSE`.
