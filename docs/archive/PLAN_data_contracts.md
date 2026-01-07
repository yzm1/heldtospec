# Plan: Data Contracts

## Overview

Data contracts are formal agreements between data producers and consumers that define:
- **Schema**: Expected columns, types, constraints
- **SLAs**: Freshness, completeness, quality thresholds
- **Ownership**: Who produces, who consumes, who to contact
- **Versioning**: How the contract evolves over time

This is the "killer feature" that positions Quivra against paid tools like Monte Carlo, Atlan, and Soda.

## Goals

1. Define contracts in YAML alongside or within Quivra configs
2. Verify data against contracts (`quivra contract verify`)
3. Generate contracts from existing data (`quivra contract init`)
4. Detect breaking changes between contract versions
5. Integrate with CI/CD for automated contract enforcement

## Non-Goals

- Contract registry/catalog (use external tools or git)
- Access control/permissions (out of scope)
- Real-time contract monitoring (batch only)

## Contract Schema

```yaml
# contracts/orders.contract.yaml
contract:
  name: orders_v1
  version: "1.0.0"
  description: "Order data from checkout service"
  
  owner:
    team: checkout-team
    slack: "#checkout-alerts"
    email: checkout@company.com
  
  consumers:
    - team: analytics
      use_case: "Revenue dashboards"
    - team: ml-platform  
      use_case: "Demand forecasting features"

  schema:
    columns:
      - name: order_id
        type: Int64
        nullable: false
        unique: true
        description: "Primary key"
      
      - name: customer_id
        type: Int64
        nullable: false
        references: customers.customer_id  # FK constraint
      
      - name: order_date
        type: Date
        nullable: false
      
      - name: total_amount
        type: Float64
        nullable: false
        constraints:
          - min: 0
          - max: 1000000
      
      - name: status
        type: String
        nullable: false
        allowed_values: ["pending", "shipped", "delivered", "cancelled"]

  sla:
    freshness:
      max_age: "24h"
      timestamp_column: updated_at
    
    completeness:
      min_rows: 1000
      max_null_percentage: 5
    
    quality:
      min_validity: 0.99  # 99% of rows pass all checks

  # Optional: Additional Quivra checks beyond schema
  checks:
    - name: no_future_orders
      expr: pl.col("order_date") <= pl.lit(datetime.now().date())
    
    - name: amount_matches_items
      # Custom metric reference
      metric: order_amount_consistency
```

## CLI Interface

```bash
# Initialize contract from existing data
quivra contract init data/orders.parquet --output contracts/orders.contract.yaml
quivra contract init data/orders.parquet --strictness relaxed

# Verify data against contract
quivra contract verify data/orders.parquet --contract contracts/orders.contract.yaml
quivra contract verify --config config.yaml  # Use contract from config

# Check for breaking changes between versions
quivra contract diff contracts/orders_v1.yaml contracts/orders_v2.yaml

# Validate contract file syntax
quivra contract lint contracts/orders.contract.yaml

# Generate documentation from contract
quivra contract docs contracts/orders.contract.yaml --output docs/orders.md
```

## Architecture

```
src/quivra/contracts/
├── __init__.py
├── models.py          # Pydantic models for contract schema
├── parser.py          # Load and validate contract YAML
├── verifier.py        # Verify data against contract
├── generator.py       # Generate contract from data (uses infer/)
├── differ.py          # Compare contract versions
└── cli.py             # CLI commands
```

## Integration with Existing Features

### Schema Inference (Phase 12.4)
- `contract init` reuses inference logic
- Adds ownership/SLA metadata on top

### Metrics
- Contract constraints map to existing metrics:
  - `nullable: false` → `completeness` = 100%
  - `unique: true` → `uniqueness` = 100%
  - `min/max` → `value_range`
  - `allowed_values` → `allowed_values` metric
  - `references` → `referential_integrity`

### Config Integration
```yaml
# In regular quivra config
datasets:
  - name: orders
    contract: contracts/orders.contract.yaml  # Load contract
    files:
      - path: data/orders.parquet
```

## Breaking Change Detection

| Change Type | Breaking? | Example |
|-------------|-----------|---------|
| Remove column | Yes | Drop `customer_id` |
| Add required column | Yes | Add non-nullable `region` |
| Change type | Yes | `order_id` Int64 → String |
| Tighten constraint | Yes | `min: 0` → `min: 10` |
| Add optional column | No | Add nullable `notes` |
| Loosen constraint | No | `max: 100` → `max: 1000` |
| Add new allowed_value | No | Add "refunded" to status |
| Remove allowed_value | Yes | Remove "pending" from status |

## Implementation Phases

### Phase 1: Core Contract Model (Must)
- Define Pydantic models for contract schema
- Parse and validate contract YAML files
- `quivra contract lint` command

### Phase 2: Contract Verification (Must)
- Verify data against contract
- Map contract constraints to metrics
- Generate verification report

### Phase 3: Contract Generation (Should)
- Generate contract from data using inference
- Interactive refinement (--interactive flag)
- Sensible defaults for SLAs

### Phase 4: Version Diffing (Should)
- Compare two contract versions
- Identify breaking vs non-breaking changes
- Machine-readable diff output

### Phase 5: Documentation (Should)
- Generate markdown docs from contract
- Include schema table, SLAs, ownership
- Mermaid diagram of relationships

### Phase 6: Advanced Features (Could)
- Contract inheritance (base + overrides)
- Multi-table contracts (related tables)
- Contract templates (e.g., "standard_dimension_table")

## Success Metrics

- Contract verification runs in < 5s for 10M rows
- 100% of contract constraints map to existing metrics
- Breaking change detection has zero false negatives

## Open Questions

1. Should contracts be separate files or embedded in config?
   - **Decision**: Support both. Separate for reuse, embedded for simple cases.

2. How to handle contract evolution in git?
   - **Recommendation**: Semantic versioning, breaking changes require major bump

3. Integration with data catalogs?
   - **Defer**: Out of scope for v1, but design for future OpenMetadata/Atlan integration

## References

- [Data Contracts Specification](https://datacontract.com/)
- [PayPal Data Contract Template](https://github.com/paypal/data-contract-template)
- [Great Expectations Expectations](https://docs.greatexpectations.io/docs/reference/expectations/)
- ADR-0018: Schema Inference
