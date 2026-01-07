# Cross-Table Validation: Option H - Task-Level References

## Overview

Option H introduces a `references:` block at the **analysis task level** that declares which other data sources a task needs access to. This enables cross-table validation metrics like referential integrity, orphan detection, and join cardinality checks.

## Motivation

Current limitations:
- Metrics receive only a single `LazyFrame` (the task's `source`)
- No mechanism to access other loaded data sources
- Cross-table validations (FK checks, join quality) are impossible

Requirements:
- Support N-table validation scenarios (star schemas, composite FKs)
- Validate references at config parse time (fail fast)
- Clear, self-documenting config syntax
- Minimal changes to existing metrics

## Design

### Config Syntax

```yaml
data_sources:
  - name: orders
    files:
      - alias: orders
        path: orders.csv

  - name: customers
    files:
      - alias: customers
        path: customers.csv

  - name: products
    files:
      - alias: products
        path: products.csv

analysis_tasks:
  - name: validate_orders
    dataset: orders
    scope: each_column
    
    references:                    # NEW: declare related tables
      customers: customers         # alias: data_source_name
      products: products
    
    column_metrics:
      - cols: [customer_id]
        metrics:
          - name: referential_integrity
            parameters:
              parent: customers     # references alias from 'references:' block
              parent_column: id
              
      - cols: [product_id]
        metrics:
          - name: referential_integrity
            parameters:
              parent: products
              parent_column: id
    
    # Table-level metrics can also access references
    table:
      - name: all_fks_valid
      - name: orphan_summary
```

### Star Schema Example

```yaml
analysis_tasks:
  - name: validate_fact_sales
    dataset: fact_sales
    scope: table
    
    references:
      customers: dim_customers
      products: dim_products
      time: dim_time
      geography: dim_geography
      promotions: dim_promotions
    
    table:
      - name: star_schema_integrity
        parameters:
          checks:
            - column: customer_id
              parent: customers
              parent_column: id
            - column: product_id
              parent: products
              parent_column: id
            - column: time_id
              parent: time
              parent_column: id
            - column: geo_id
              parent: geography
              parent_column: id
```

### Model Changes

```python
# src/quivra/config/models.py

class AnalysisTask(BaseModel):
    name: str
    data_source_name: str = Field(
        serialization_alias="dataset", 
        validation_alias="dataset"
    )
    
    # NEW: Cross-table references
    references: dict[str, str] = Field(
        default_factory=dict,
        description="Alias → data_source_name mapping for cross-table metrics"
    )
    
    # ... existing fields ...
```

### Validation at Parse Time

```python
# src/quivra/config/loader.py (or validation module)

def validate_references(config: RootConfig) -> list[str]:
    """Validate that all references point to valid data sources."""
    errors = []
    source_names = {ds.name for ds in config.data_sources}
    
    for task in config.analysis_tasks:
        for alias, source_name in task.references.items():
            if source_name not in source_names:
                errors.append(
                    f"Task '{task.name}': references alias '{alias}' "
                    f"points to unknown data source '{source_name}'. "
                    f"Available: {sorted(source_names)}"
                )
    
    return errors
```

### Metric Signature Extension

Metrics that need cross-table access declare a `references` parameter:

```python
# src/metrics/cross_table.py

def referential_integrity(
    df: pl.LazyFrame,
    column: str,
    references: dict[str, pl.LazyFrame],  # Injected by evaluator
    parent: str,                           # User parameter
    parent_column: str,                    # User parameter
) -> MetricResult:
    """Check that all values in column exist in parent table."""
    if parent not in references:
        return MetricResult(
            value=None,
            error=f"Parent table '{parent}' not in references. "
                  f"Available: {list(references.keys())}"
        )
    
    parent_df = references[parent]
    
    # Get unique values from parent
    parent_values = parent_df.select(pl.col(parent_column)).unique()
    
    # Anti-join to find orphans
    orphans = df.join(
        parent_values,
        left_on=column,
        right_on=parent_column,
        how="anti"
    )
    
    orphan_count = orphans.select(pl.count()).collect().item()
    total_count = df.select(pl.count()).collect().item()
    
    valid_ratio = 1.0 - (orphan_count / total_count) if total_count > 0 else 1.0
    
    return MetricResult(
        value=valid_ratio,
        details={
            "orphan_count": orphan_count,
            "total_count": total_count,
            "parent_table": parent,
            "parent_column": parent_column,
        },
        passed=orphan_count == 0,
    )
```

### Evaluator Changes

The evaluator detects if a metric accepts `references` and injects it:

```python
# src/quivra/evaluator.py

import inspect

def _apply_metric_and_get_value(
    metric_name: str,
    metric_fn: Callable[..., Any],
    data_input: pl.LazyFrame,
    parameters: dict[str, Any],
    task_name: str,
    column_name: str | None = None,
    references: dict[str, pl.LazyFrame] | None = None,  # NEW
) -> MetricResult:
    """Apply a metric, injecting references if the metric accepts them."""
    
    # Check if metric accepts 'references' parameter
    sig = inspect.signature(metric_fn)
    accepts_references = "references" in sig.parameters
    
    call_kwargs = parameters.copy()
    
    if accepts_references and references is not None:
        call_kwargs["references"] = references
    
    # ... rest of metric invocation ...
```

### Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│                        Config Load                          │
├─────────────────────────────────────────────────────────────┤
│ 1. Parse YAML                                               │
│ 2. Validate references → source names exist                 │
│ 3. Build RootConfig                                         │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      Pipeline Run                           │
├─────────────────────────────────────────────────────────────┤
│ 1. Load all data sources → Dict[str, LazyFrame]             │
│ 2. For each analysis_task:                                  │
│    a. Get primary df from data_sources[task.dataset]        │
│    b. Build references dict from task.references            │
│       references = {                                        │
│         alias: data_sources[source_name]                    │
│         for alias, source_name in task.references.items()   │
│       }                                                     │
│    c. Run metrics, passing references to those that need it │
└─────────────────────────────────────────────────────────────┘
```

## Metrics Enabled by This Design

### Phase 13.1: Referential Integrity
- `referential_integrity` - FK exists in parent (ratio)
- `orphan_count` - rows that fail to join
- `orphan_rows` - sample of failing rows (first N)
- `lookup_coverage` - % of parent values used

### Phase 13.2: Join Cardinality
- `join_cardinality` - detect 1:1, 1:N, N:1, N:M
- `cardinality_violations` - which keys break expected cardinality

### Custom Cross-Table Checks
- `balance_reconciliation` - sum(detail) = header.total
- `date_consistency` - order.date >= customer.created_at
- `hierarchy_valid` - child.parent_id valid at each level

## Error Messages

### Config Validation
```
ConfigError: Task 'validate_orders' references alias 'cusomters' 
pointing to unknown data source 'cusomters'.

Available data sources: ['customers', 'orders', 'products']

Did you mean: 'customers'?
```

### Runtime (metric)
```
MetricError: referential_integrity on column 'customer_id':
Parent table 'customers' not found in references.

Available references: ['products']

Hint: Add 'customers: <data_source>' to the task's references block.
```

## Migration Path

1. Existing metrics unchanged - no `references` param, no injection
2. New cross-table metrics declare `references: dict[str, pl.LazyFrame]`
3. Configs without `references:` work exactly as before
4. Docs updated with cross-table examples

## Pros

- **Task-scoped**: Each task declares its own dependencies
- **Validated upfront**: Unknown references caught at config parse
- **Self-documenting**: Config shows all table relationships
- **Scales to N tables**: Star schemas, complex joins
- **Clean metric API**: `references` param is explicit contract

## Cons

- **Slight verbosity**: Must declare references explicitly
- **No global reuse**: Same relationship declared per-task (but explicit is good)

## Alternatives Considered

- **Option C (per-metric references)**: Doesn't scale to star schemas
- **Option I (global joins)**: More upfront config, good for shared relationships

## Implementation Tasks

See TASK_TRACKER.md Phase 13.1.x for detailed breakdown.

## Open Questions

1. Should `references` support glob patterns for "all dimension tables"?
2. Should we auto-infer FK relationships from column name conventions (`*_id`)?
3. Should there be a `@requires_references("customers", "products")` decorator for validation?

## Decision

Proceed with Option H as primary cross-table mechanism. Can layer Option I (global joins) later if needed.
