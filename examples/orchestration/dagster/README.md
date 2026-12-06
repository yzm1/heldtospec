# Dagster integration examples

This directory contains examples of integrating HeldToSpec with Dagster for data quality validation in modern data pipelines.

## Overview

[Dagster](https://dagster.io/) is a data orchestrator for building, testing, and monitoring data pipelines. Unlike traditional task-based orchestrators (like Airflow), Dagster uses an **asset-based** approach where you define and manage data assets rather than tasks.

These examples demonstrate how to use HeldToSpec for data quality validation within Dagster pipelines, following Dagster's asset-oriented patterns.

## Prerequisites

- Python 3.11+
- Dagster 1.13.1
- HeldToSpec 0.4.0+

## Installation

```bash
cd examples/orchestration/dagster
python -m pip install -r requirements.txt
python -m pip install heldtospec

# Contributors working in a checkout can install the repository instead:
# python -m pip install -e ../../..
```

## Running the examples

### Launch Dagster UI

```bash
cd examples/orchestration/dagster
dagster dev
```

This will:
1. Start the Dagster web server
2. Load all assets from `repository.py`, which `workspace.yaml` points it at
3. Serve the UI at http://localhost:3000

### Materialize assets

In the Dagster UI:
1. Navigate to **Assets** tab
2. Select an asset (e.g., `processed_orders`)
3. Click **Materialize**
4. Watch the execution in real-time

Dagster will automatically materialize all upstream dependencies in the correct order.

## Examples

### 1. Simple validation (`simple_validation.py`)

**Pipeline:** `raw_orders` → `validated_orders` → `processed_orders`

This demonstrates the basic pattern:
- **raw_orders**: Source data asset
- **validated_orders**: Runs HeldToSpec validation; fails if checks don't pass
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

### 2. Quality gates (`quality_gates.py`)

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
- Explicit quality-gate pattern

**Try it:**
```bash
# In Dagster UI, materialize loaded_customers
# Watch all five stages execute with validation gates
```

## Understanding the integration

### Dagster's asset-based approach

Unlike Airflow's task-based DAGs, Dagster focuses on **data assets**:

```python
@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    """Validate orders data using HeldToSpec."""
    from heldtospec import validate
    
    results = validate("config/orders_validation.yaml")
    
    if not results.passed:
        raise ValueError("Validation failed")
    
    return {"status": "validated"}
```

### Key differences from Airflow

| Aspect | Airflow | Dagster |
|--------|---------|---------|
| Primary Unit | Task | Asset |
| Dependencies | Task → Task | Asset → Asset (via parameters) |
| Failure Handling | Task fails, DAG stops | Asset fails, dependents skip |
| Results | XCom | Asset return values |
| UI Focus | Task logs | Asset metadata + lineage |
| Paradigm | "Do this, then that" | "These data assets depend on those" |

### Why use HeldToSpec with Dagster?

1. **Asset-level quality**: Each asset can have its own validation
2. **Fail-fast**: Validation failures prevent downstream execution
3. **Metadata-rich**: Validation results appear in Dagster UI
4. **Declarative**: Assets declare their quality requirements
5. **Composable**: Validation assets compose with other assets

## Configuration

### Validation configs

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
     - name: my_data
       files:
         - alias: input
           path: /path/to/your/data.parquet
   ```

2. **Modify validation tasks**:
   ```yaml
   validate:
     - name: required_fields
       dataset: my_data
       scope: each_column
       columns:
         customer_id: [column_null_percentage]
         order_date: [column_null_percentage]
       thresholds:
         column_null_percentage: {max: 1.0}
   ```

3. **Adjust asset logic** in Python files:
   ```python
   config_path = "/path/to/your/config.yaml"
   results = validate(config_path)
   ```

## Patterns and best practices

### Pattern 1: validation as dependency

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

### Pattern 2: validation within asset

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

### Pattern 3: multiple quality gates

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

### Metadata best practices

Attach validation results as metadata for visibility:

```python
from dagster import MetadataValue


@asset
def validated_data(context: AssetExecutionContext) -> dict:
    results = validate("config.yaml")

    context.add_output_metadata(
        {
            "validation_passed": results.passed,
            "metric_count": len(results.results),
            "violation_count": len(results.violations),
            "heldtospec_exit_code": results.exit_code,
        }
    )

    if not results.passed:
        raise ValueError("Validation failed")

    return {"status": "validated"}
```

### Logging best practices

Use Dagster's context logger (appears in UI):

```python
@asset
def validated_data(context: AssetExecutionContext) -> dict:
    context.log.info("Starting validation...")  # ✓ Good
    # print("Starting validation...")           # ✗ Bad (won't show in UI)

    results = validate("config.yaml")

    for violation in results.violations:
        context.log.warning(
            f"{violation['metric']}[{violation['column']}]: {violation['value']}"
        )

    return {"status": "validated"}
```

## Testing failure scenarios

### Test 1: validation failure

Modify a validation config to fail:

```yaml
sources:
  - name: orders
    files:
      - alias: input
        path: data/orders.csv
validate:
  - name: force_failure
    dataset: orders
    scope: each_column
    columns:
      order_id: [column_null_percentage]
    thresholds:
      column_null_percentage: {max: -1}  # Any computed percentage fails
```

Materialize the asset and observe:
- Validation asset fails
- Downstream assets are skipped (shown in gray in UI)
- Error details in logs

### Test 2: missing data

Point a config to a non-existent file:

```yaml
sources:
  - name: my_data
    files:
      - alias: input
        path: /nonexistent/file.csv
```

Observe how the error is handled and logged.

## Comparison with Airflow integration

Both Airflow and Dagster examples use the same underlying HeldToSpec API:

```python
from heldtospec import validate

results = validate("config.yaml")
```

The difference is in orchestration patterns:

### Airflow (task-based)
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

### Dagster (asset-based)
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

### Issue: assets not appearing in UI

**Solution:**
```bash
# Ensure you're in the correct directory
cd examples/orchestration/dagster

# Restart Dagster
dagster dev
```

### Issue: import errors

**Solution:**
```bash
# Ensure HeldToSpec is installed
python -m pip install heldtospec

```

### Issue: config files not found

**Solution:**
The assets locate their configs themselves. The data paths inside
the configs (`data/orders.csv`, `data/customers.csv`) resolve against the working
directory, and `dagster dev` looks for `workspace.yaml` there too. Run
`dagster dev` from the `dagster/` directory:
```bash
cd examples/orchestration/dagster
dagster dev
```

### Issue: validation always passes (or fails)

**Solution:**
Check the sample data in `data/` and validation config in `config/`. The examples use simple CSV files that should pass basic validation. Modify configs to test failure scenarios.

## Directory structure

```
dagster/
├── README.md                           # This file
├── requirements.txt                    # Python dependencies
├── repository.py                       # Dagster repository definition
├── workspace.yaml                      # Tells `dagster dev` to load repository.py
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

## Next steps

### For production use

1. **Replace sample data**: Point configs to your actual data sources
2. **Customize validation**: Add tasks specific to your data quality requirements
3. **Add scheduling**: Use Dagster schedules for automated runs
4. **Integrate sensors**: React to upstream data changes
5. **Add asset checks**: Use Dagster 1.13.1 asset checks feature

### Exploring Dagster features

1. **Asset groups**: Organize assets into logical groups
2. **Partitioned assets**: Handle time-series or sharded data
3. **Resources**: Configure connections and configs
4. **Sensors**: Trigger pipelines on events
5. **Schedules**: Automate pipeline runs

### Related documentation

- **Airflow Integration**: `../airflow/README.md`
- **HeldToSpec Configuration**: `../../../docs/CONFIG_REFERENCE.md`
- **Custom Metrics**: `../../../docs/CUSTOM_METRICS.md`
- **HeldToSpec CLI**: `../../../docs/CLI.md`

## References

- **Dagster Docs**: https://docs.dagster.io/
- **Software-Defined Assets**: https://docs.dagster.io/concepts/assets/software-defined-assets
- **Asset Checks**: https://docs.dagster.io/concepts/assets/asset-checks
- **HeldToSpec GitHub**: https://github.com/yzm1/heldtospec

## License

Same as HeldToSpec main project. See `../../../LICENSE`.
