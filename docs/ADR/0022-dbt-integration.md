# 22. dbt Integration Strategy

Date: 2026-01-04

## Status

Proposed

## Context

dbt (data build tool) is widely used for data transformations. dbt users need:
1. Data quality checks beyond dbt's built-in tests
2. Validation of model contracts (dbt 1.5+)
3. Integration with existing dbt workflows

Quivra can complement dbt by providing Polars-powered validation.

## Decision

Implement dbt integration in three phases:

### Phase 1: Contract Test Generation

Generate Quivra configs from dbt model contracts:

```bash
quivra dbt import --project-dir ./my_dbt_project --output quivra_config.yaml
```

**dbt contract (schema.yml):**
```yaml
models:
  - name: orders
    config:
      contract:
        enforced: true
    columns:
      - name: order_id
        data_type: int
        constraints:
          - type: not_null
          - type: unique
      - name: amount
        data_type: decimal(10,2)
        constraints:
          - type: not_null
```

**Generated Quivra config:**
```yaml
datasets:
  - name: orders
    files:
      - alias: orders
        path: target/orders.parquet  # Or resolved from manifest

checks:
  - name: orders_contract
    dataset: orders
    scope: each_column
    default_metrics:
      - type_check
      - completeness
    column_metrics:
      - cols: [order_id]
        metrics:
          - uniqueness
    thresholds:
      completeness:
        eq: 1.0
      uniqueness:
        eq: 1.0
```

### Phase 2: Manifest Parsing

Read `target/manifest.json` to:
- Discover all models and their output paths
- Extract column metadata
- Resolve refs between models

```python
from quivra.dbt import parse_manifest

manifest = parse_manifest("target/manifest.json")
for model in manifest.models:
    print(f"{model.name}: {model.columns}")
```

### Phase 3: CLI Integration

```bash
# Validate all dbt models in a project
quivra run --dbt-project ./my_dbt_project

# Validate specific models
quivra run --dbt-project . --models orders,customers

# Run after dbt build
dbt build && quivra run --dbt-project .
```

### What dbt Integration is NOT

- **Not a dbt adapter**: Quivra doesn't run inside dbt
- **Not a replacement for dbt tests**: Use both
- **Not tied to dbt Cloud**: Works with dbt-core

### Workflow

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│  dbt build  │ ──> │   Quivra    │ ──> │  Results    │
│             │     │  validate   │     │  (JSON/etc) │
└─────────────┘     └─────────────┘     └─────────────┘
       │                   │
       └── manifest.json ──┘
           run_results.json
           target/*.parquet
```

## Consequences

### Positive
- Leverage dbt's existing metadata
- Single source of truth for contracts
- Familiar workflow for dbt users
- Polars speed for large model outputs

### Negative
- Dependency on dbt's manifest format (may change between versions)
- Must keep up with dbt releases
- Complex manifest parsing

### Mitigations
- Pin to specific dbt-core version ranges
- Use dbt's official manifest schema
- Fallback to manual config if parsing fails

## References

- Task Tracker 10.5: dbt Integration
- dbt contracts: https://docs.getdbt.com/docs/collaborate/govern/model-contracts
- dbt manifest: https://docs.getdbt.com/reference/artifacts/manifest-json
