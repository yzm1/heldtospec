# Plan: Dagster Asset Integration Example (Task 19.11.2)

**Date:** 2026-01-10
**Owner:** A3
**Complexity:** Medium
**Dependencies:** None (parallel to Airflow example)

## Objective

Create a complete Dagster integration example demonstrating how to use Quivra for data quality validation within Dagster pipelines. The example should follow Dagster's asset-based approach and demonstrate modern data pipeline patterns.

## Current State Analysis

### Existing Infrastructure

1. **Airflow Integration** (19.11.1 - completed):
   - Located in `examples/orchestration/airflow/`
   - Demonstrates Python operator pattern with `validate()` API
   - Two DAG examples: simple ETL and advanced quality gates
   - Config files in `config/`, sample data in `data/`

2. **ADR-0019: Orchestrator Integration**:
   - Principle: Python API is the integration point
   - Separate packages per orchestrator (future: `quivra-dagster`)
   - Current task: Show example with direct API usage
   - Future task 11.2.3: Create `quivra-dagster` package

3. **Quivra Python API**:
   ```python
   from quivra import validate

   results = validate("config.yaml")  # Returns ValidationResults
   ```

### Dagster-Specific Considerations

Dagster uses a fundamentally different paradigm from Airflow:
- **Assets not Tasks**: Dagster focuses on data assets (the outputs)
- **Materialization**: Assets are "materialized" when their code runs
- **Dependencies**: Assets declare upstream dependencies explicitly
- **Software-Defined Assets**: Pure Python functions with decorators

### Key Differences from Airflow

| Aspect | Airflow | Dagster |
|--------|---------|---------|
| Paradigm | Task-based workflow | Asset-based data pipeline |
| Primary Unit | Task/Operator | Asset |
| Success Indicator | Task success | Asset materialization |
| Scheduling | DAG schedule | Asset schedule |
| Retries | Task-level | Asset-level |

## Design Decisions

### 1. Example Structure

```
examples/orchestration/dagster/
├── README.md                 # Setup and usage guide
├── requirements.txt          # Dagster dependencies
├── repository.py             # Dagster repository definition
├── assets/
│   ├── __init__.py
│   ├── simple_validation.py  # Basic example: validate before asset
│   └── quality_gates.py      # Advanced: multi-stage validation
├── config/
│   ├── orders_validation.yaml
│   └── customers_validation.yaml
└── data/
    ├── orders.csv
    └── customers.csv
```

### 2. Integration Patterns

#### Pattern A: Validation as Asset Dependency

```python
from dagster import asset, AssetExecutionContext
from quivra import validate


@asset
def raw_orders(context: AssetExecutionContext) -> dict:
    """Raw orders data (assumed to exist)."""
    return {"path": "data/orders.csv"}


@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    """Validate orders data using Quivra."""
    results = validate("config/orders_validation.yaml")

    if not results.passed:
        raise ValueError(f"Validation failed: {results.failed_task_count} tasks")

    context.log.info(f"Validation passed: {results.passed_task_count} tasks")
    return {"validation_results": results.to_dict()}


@asset
def processed_orders(context: AssetExecutionContext, validated_orders: dict) -> dict:
    """Process orders (only runs if validation passed)."""
    # Processing logic here
    return {"status": "processed"}
```

#### Pattern B: Validation within Asset Logic

```python
@asset
def quality_checked_customers(context: AssetExecutionContext) -> dict:
    """Load and validate customers in one step."""
    
    # Step 1: Load data
    context.log.info("Loading customer data...")
    
    # Step 2: Validate
    context.log.info("Running quality checks...")
    results = validate("config/customers_validation.yaml")
    
    if not results.passed:
        context.log.error("Quality checks failed")
        for task in results.failed_tasks:
            context.log.error(f"  - {task.name}: {task.error}")
        raise ValueError("Data quality checks failed")
    
    # Step 3: Return validated data reference
    context.log.info("Quality checks passed")
    return {"path": "data/customers_validated.csv", "row_count": 1000}
```

### 3. Examples to Create

#### Example 1: Simple Validation (simple_validation.py)
- Basic ETL asset pipeline
- Single validation checkpoint
- Demonstrates asset dependencies
- Shows how failure prevents downstream execution

#### Example 2: Quality Gates (quality_gates.py)
- Multi-stage pipeline (extract → validate → transform → validate → load)
- Two validation checkpoints (source and output)
- Resource management (paths, configs)
- Conditional asset materialization

### 4. Key Features to Demonstrate

1. **Asset Dependencies**: How validation assets gate downstream processing
2. **Failure Handling**: Validation failures prevent materialization
3. **Logging Integration**: Use Dagster's context logger
4. **Metadata**: Attach validation results as asset metadata
5. **Asset Checks** (optional): Use Dagster 1.5+ asset checks feature

## Implementation Plan

### Phase 1: Directory Structure and Config

1. Create directory structure
2. Copy/adapt config files from Airflow example
3. Copy/adapt sample data from Airflow example
4. Create requirements.txt with Dagster dependencies

### Phase 2: Simple Example

1. Create `assets/simple_validation.py`:
   - `raw_orders` asset (data source)
   - `validated_orders` asset (runs Quivra)
   - `processed_orders` asset (downstream processing)
2. Create `repository.py` to register assets

### Phase 3: Advanced Example

1. Create `assets/quality_gates.py`:
   - `raw_customers` (source data)
   - `source_validated_customers` (validate raw)
   - `transformed_customers` (business logic)
   - `output_validated_customers` (validate transformed)
   - `loaded_customers` (final materialization)
2. Demonstrate multi-stage validation pattern

### Phase 4: Documentation

1. Write comprehensive README.md:
   - Prerequisites (Python 3.10+, Dagster 1.5+)
   - Installation instructions
   - Running the examples
   - Understanding the patterns
   - Comparison with Airflow approach
   - Next steps / future work
2. Add usage examples and expected outputs

### Phase 5: Testing and Polish

1. Test locally with `dagster dev`
2. Verify asset materialization works
3. Verify validation failures prevent downstream execution
4. Test with actual sample data
5. Final documentation review

## File List

### New Files

1. `examples/orchestration/dagster/README.md` - Complete setup and usage guide
2. `examples/orchestration/dagster/requirements.txt` - Dagster dependencies
3. `examples/orchestration/dagster/repository.py` - Dagster repository definition
4. `examples/orchestration/dagster/assets/__init__.py` - Package init
5. `examples/orchestration/dagster/assets/simple_validation.py` - Basic example
6. `examples/orchestration/dagster/assets/quality_gates.py` - Advanced example
7. `examples/orchestration/dagster/config/orders_validation.yaml` - Config (copied)
8. `examples/orchestration/dagster/config/customers_validation.yaml` - Config (copied)
9. `examples/orchestration/dagster/data/orders.csv` - Sample data (copied)
10. `examples/orchestration/dagster/data/customers.csv` - Sample data (copied)

### Modified Files

None (standalone example)

## Dependencies and Versions

```txt
# requirements.txt
dagster==1.6.0          # Core framework
dagster-webserver==1.6.0  # UI for local development
quivra>=0.3.0           # Our package
```

## Testing Strategy

### Manual Testing

1. **Setup Test**:
   ```bash
   cd examples/orchestration/dagster
   pip install -r requirements.txt
   ```

2. **Launch Dagster UI**:
   ```bash
   dagster dev
   ```

3. **Materialize Assets**:
   - Open http://localhost:3000
   - Navigate to Assets tab
   - Click "Materialize" on `processed_orders`
   - Verify validation runs and gates correctly

4. **Test Failure Scenario**:
   - Modify config to fail validation
   - Attempt to materialize
   - Verify downstream assets don't run

### Expected Behaviors

1. **Success Path**:
   - Raw data loaded
   - Validation passes
   - Validation results logged
   - Downstream assets materialize
   - UI shows all assets green

2. **Failure Path**:
   - Raw data loaded
   - Validation fails with clear error message
   - Validation asset marked as failed
   - Downstream assets not attempted
   - UI shows validation asset red, downstream gray

## Examples and Patterns

### Dagster Asset with Metadata

```python
from dagster import asset, AssetExecutionContext, MetadataValue


@asset
def validated_orders(context: AssetExecutionContext, raw_orders: dict) -> dict:
    """Validate orders with comprehensive metadata."""
    from quivra import validate

    results = validate("config/orders_validation.yaml")

    # Attach metadata to asset
    context.add_output_metadata(
        {
            "validation_passed": results.passed,
            "total_tasks": len(results.tasks),
            "passed_tasks": results.passed_task_count,
            "failed_tasks": results.failed_task_count,
            "validation_report": MetadataValue.md(
                results.to_markdown()  # If available
            ),
        }
    )

    if not results.passed:
        raise ValueError("Validation failed")

    return {"status": "validated"}
```

### Using Dagster Resources

```python
from dagster import asset, ConfigurableResource


class QuivraConfig(ConfigurableResource):
    config_path: str
    fail_fast: bool = True


@asset
def validated_data(context: AssetExecutionContext, quivra: QuivraConfig) -> dict:
    """Validate using configured resource."""
    from quivra import validate

    results = validate(quivra.config_path, fail_fast=quivra.fail_fast)

    if not results.passed:
        raise ValueError("Validation failed")

    return {"status": "validated"}
```

## Integration with Broader Architecture

### Future: quivra-dagster Package (Task 11.2.3)

The current example uses direct API calls. In the future, a separate package will provide:

```python
# Future API (reference only)
from quivra_dagster import quivra_resource, quivra_asset


@quivra_asset(config_path="orders.yaml")
def validated_orders(context):
    # Automatically runs validation and handles failures
    return context.resources.quivra.results
```

Current example demonstrates the pattern without the abstraction layer.

### Comparison: Airflow vs Dagster

| Feature | Airflow Example | Dagster Example |
|---------|----------------|-----------------|
| Entry Point | PythonOperator | @asset decorator |
| Failure Handling | Task fails → DAG stops | Asset fails → dependents don't run |
| Results Passing | XCom | Asset return values |
| UI | Task logs | Asset metadata + logs |
| Scheduling | DAG schedule | Asset schedule |
| Retry Logic | Task retries | Asset retries |

Both use the same `validate()` API under the hood.

## Common Pitfalls and Solutions

### Pitfall 1: Forgetting Asset Dependencies

```python
# WRONG: No dependency specified
@asset
def validated_orders():
    results = validate("config.yaml")


# RIGHT: Explicit dependency
@asset
def validated_orders(raw_orders: dict):
    results = validate("config.yaml")
```

### Pitfall 2: Not Using Context Logger

```python
# WRONG: Using print or global logger
@asset
def validated_orders():
    print("Running validation")  # Won't appear in Dagster UI


# RIGHT: Use context logger
@asset
def validated_orders(context: AssetExecutionContext):
    context.log.info("Running validation")  # Shows in UI
```

### Pitfall 3: Swallowing Validation Failures

```python
# WRONG: Catching exception without re-raising
@asset
def validated_orders(context: AssetExecutionContext):
    try:
        results = validate("config.yaml")
        return {"status": "done"}
    except Exception as e:
        context.log.error(f"Validation failed: {e}")
        return {"status": "failed"}  # Asset still materializes!


# RIGHT: Let exception propagate
@asset
def validated_orders(context: AssetExecutionContext):
    results = validate("config.yaml")
    if not results.passed:
        raise ValueError("Validation failed")
    return {"status": "validated"}
```

## Success Criteria

- [ ] Directory structure created
- [ ] Sample configs and data in place
- [ ] Simple validation example works
- [ ] Advanced quality gates example works
- [ ] README.md is comprehensive and accurate
- [ ] Assets materialize successfully in Dagster UI
- [ ] Validation failures correctly prevent downstream execution
- [ ] Logs appear correctly in Dagster UI
- [ ] Metadata attached to assets
- [ ] Example can be run locally with `dagster dev`

## Timeline

Estimated: 2-3 hours

1. Setup (30 min): Directory structure, configs, data
2. Simple example (45 min): Basic asset pipeline
3. Advanced example (60 min): Multi-stage validation
4. Documentation (30 min): README and inline docs
5. Testing (15 min): Local verification

## References

- Task 19.11.1: Airflow integration example (completed)
- Task 11.2.3: Future `quivra-dagster` package
- ADR-0019: Orchestrator integration approach
- Dagster docs: https://docs.dagster.io/concepts/assets/software-defined-assets
- Dagster asset checks: https://docs.dagster.io/concepts/assets/asset-checks

## Notes

- Keep example simple and focused on Quivra integration
- Don't try to demonstrate every Dagster feature
- Focus on the 80% use case: validate before downstream processing
- Document the patterns, not the entire Dagster ecosystem
- Reference Airflow example for consistency in structure
