# Plan: DSL v2 - Unified Configuration Language

## Overview

Redesign Quivra's YAML configuration to be consistent, intuitive, and powerful enough to support all features including cross-table checks, contracts, anomaly detection, and more.

## Goals

1. **Unified vocabulary**: Consistent naming across all features
2. **Composable**: Mix and match checks, scopes, conditions
3. **Extensible**: Easy to add new features without breaking changes
4. **Discoverable**: Self-documenting, IDE-friendly (JSON schema)
5. **Minimal boilerplate**: Common cases should be concise

## Non-Goals

- Python DSL (YAML only for v1)
- Visual config builder
- Real-time config reloading

## Design Principles

1. **Nouns over verbs**: `datasets`, `checks`, `conditions` (not `validate_data`, `check_columns`)
2. **Singular things are singular**: `dataset: orders` not `datasets: [orders]` when one
3. **Defaults are sensible**: Minimal config should work
4. **Explicit is better than magic**: No hidden behavior
5. **Errors are helpful**: Suggest fixes, show valid options

## Vocabulary

| v1 Term | v2 Term | Rationale |
|---------|---------|-----------|
| `data_sources` / `datasets` | `datasets` | Unified, clear |
| `analysis_tasks` / `estimators` | `checks` | Clearer intent |
| `view` / `scope` | `scope` | How to slice data |
| `thresholds` | `conditions` / `expect` | More expressive |
| `strategy_options` | `options` | Shorter |
| `default_metrics` | `metrics` | Simpler |
| `column_metrics` | `by_column` | Clearer structure |

## DSL v2 Structure

```yaml
# quivra.yaml - Complete example

version: "2"  # DSL version

# ═══════════════════════════════════════════════════════════════════
# DATASETS: Define data sources and their locations
# ═══════════════════════════════════════════════════════════════════
datasets:
  orders:
    source: data/orders.parquet
    # OR for multiple files:
    # source:
    #   - data/orders_2024.parquet
    #   - data/orders_2025.parquet
    
    # Optional: Contract reference
    contract: contracts/orders.contract.yaml
    
    # Optional: Column selection
    columns:
      include: [order_id, customer_id, amount, status]
      # OR exclude: [internal_notes]
    
    # Optional: Row filtering
    filter: pl.col("status") != "test"

  customers:
    source: data/customers.parquet

  # Joined dataset
  orders_with_customers:
    join:
      left: orders
      right: customers
      on: customer_id
      how: left

# ═══════════════════════════════════════════════════════════════════
# CHECKS: Define validation rules
# ═══════════════════════════════════════════════════════════════════
checks:
  # ─────────────────────────────────────────────────────────────────
  # Simple check: One metric, one dataset
  # ─────────────────────────────────────────────────────────────────
  orders_not_empty:
    dataset: orders
    metric: row_count
    expect:
      min: 1

  # ─────────────────────────────────────────────────────────────────
  # Column check: Same metrics across all columns
  # ─────────────────────────────────────────────────────────────────
  orders_column_quality:
    dataset: orders
    scope: each_column
    metrics:
      - completeness
      - uniqueness
    expect:
      completeness:
        min: 0.95
      uniqueness:
        min: 0.80

  # ─────────────────────────────────────────────────────────────────
  # Per-column metrics: Different metrics per column
  # ─────────────────────────────────────────────────────────────────
  orders_detailed:
    dataset: orders
    scope: each_column
    by_column:
      order_id:
        metrics: [completeness, uniqueness]
        expect:
          completeness: { eq: 1.0 }
          uniqueness: { eq: 1.0 }
      
      amount:
        metrics:
          - name: value_range
            params: { min: 0, max: 100000 }
      
      status:
        metrics:
          - name: allowed_values
            params:
              values: [pending, shipped, delivered, cancelled]
      
      email:
        metrics: [email_format]

  # ─────────────────────────────────────────────────────────────────
  # Expression check: Custom Polars logic
  # ─────────────────────────────────────────────────────────────────
  orders_amount_positive:
    dataset: orders
    expr: pl.col("amount") > 0
    # Shorthand for: metric expr_check with this expression

  orders_total_matches:
    dataset: orders
    scope: each_row
    expr: pl.col("quantity") * pl.col("unit_price") == pl.col("total")

  # ─────────────────────────────────────────────────────────────────
  # Cross-table check: Referential integrity
  # ─────────────────────────────────────────────────────────────────
  customer_fk_valid:
    dataset: orders
    references:
      column: customer_id
      parent: customers.id
    expect:
      coverage: { eq: 1.0 }  # All FKs must exist

  # ─────────────────────────────────────────────────────────────────
  # Freshness check: Data recency
  # ─────────────────────────────────────────────────────────────────
  orders_fresh:
    dataset: orders
    metric: freshness
    options:
      column: updated_at
    expect:
      max_age: 24h

  # ─────────────────────────────────────────────────────────────────
  # Anomaly detection: Learn from history
  # ─────────────────────────────────────────────────────────────────
  orders_anomaly:
    dataset: orders
    scope: each_column
    metrics: [completeness, row_count]
    anomaly:
      enabled: true
      sensitivity: medium
      # No expect: block - thresholds learned automatically

  # ─────────────────────────────────────────────────────────────────
  # Grouped check: Per-partition validation
  # ─────────────────────────────────────────────────────────────────
  orders_by_region:
    dataset: orders
    scope: partitioned
    options:
      by: region
    metrics: [row_count, completeness]
    expect:
      row_count:
        min: 100  # Each region must have 100+ rows

# ═══════════════════════════════════════════════════════════════════
# OUTPUT: Where to send results
# ═══════════════════════════════════════════════════════════════════
output:
  - type: json
    path: results/validation.json
  
  - type: console
    verbosity: normal  # quiet, normal, verbose
  
  - type: webhook
    url: https://api.example.com/validation
    on: failure  # always, failure, success

# ═══════════════════════════════════════════════════════════════════
# SETTINGS: Global configuration
# ═══════════════════════════════════════════════════════════════════
settings:
  fail_fast: false
  parallel: true
  log_level: info
```

## Condition Syntax

Replace rigid `thresholds` with flexible `expect`:

```yaml
# Simple conditions
expect:
  min: 0.95
  max: 1.0
  eq: 100

# Named metric conditions
expect:
  completeness:
    min: 0.95
  uniqueness:
    min: 0.80

# Relative conditions (vs previous run)
expect:
  change:
    max: 0.05  # No more than 5% change

# Statistical conditions
expect:
  zscore:
    max: 3.0  # Within 3 standard deviations of baseline

# Combined conditions (AND)
expect:
  min: 0.95
  change:
    max: 0.05
```

## Cross-Table Reference Syntax

```yaml
# Referential integrity
customer_fk_valid:
  dataset: orders
  references:
    column: customer_id
    parent: customers.id

# Cross-table expression
order_customer_region_match:
  dataset: orders_with_customers  # Use joined dataset
  expr: pl.col("order_region") == pl.col("customer_region")

# Alternative: Inline join
order_customer_check:
  datasets:
    - orders
    - customers
  join:
    on: customer_id
  expr: ...
```

## Scope Options

```yaml
scope: each_column      # Apply to each column independently
scope: table            # Apply to entire table
scope: each_row         # Row-level validation
scope: partitioned      # Apply per partition value
  options:
    by: [region, date]
scope: sampled          # Random sample
  options:
    size: 10000         # Or size: 1%
    seed: 42
scope: windowed         # Time windows
  options:
    column: event_time
    size: 7d
    slide: 1d
```

## Schema Validation (JSON Schema)

Generate JSON Schema for IDE autocomplete:

```bash
quivra schema > quivra-config.schema.json
```

VS Code settings:
```json
{
  "yaml.schemas": {
    "./quivra-config.schema.json": ["quivra.yaml", "**/quivra/*.yaml"]
  }
}
```

## Migration from v1

```bash
# Automatic migration
quivra config migrate config_v1.yaml --output config_v2.yaml

# Validate v1 config still works (compatibility mode)
quivra validate --config config_v1.yaml --compat-v1
```

## Implementation Phases

### Phase 1: Core DSL (Must)
- Define v2 schema with Pydantic models
- Implement parser
- Backward compatibility layer for v1

### Phase 2: Vocabulary Unification (Must)
- Rename models to match v2 vocabulary
- Update all internal code
- Deprecation warnings for v1 terms

### Phase 3: Conditions (Must)
- Implement `expect:` block
- Support min/max/eq
- Named metric conditions

### Phase 4: Cross-Table (Should)
- `references:` syntax
- Inline join syntax
- Cross-table expressions

### Phase 5: Output Configuration (Should)
- `output:` block
- Multiple output targets
- Conditional output (on: failure)

### Phase 6: JSON Schema (Should)
- Generate schema from Pydantic
- Document for IDE integration
- Publish schema

### Phase 7: Migration Tool (Should)
- v1 → v2 automatic conversion
- Validation of converted config
- Report changes

### Phase 8: Advanced Conditions (Could)
- Relative conditions (change)
- Statistical conditions (zscore)
- Custom condition functions

## Success Metrics

- Config complexity reduced by 30% for common cases
- 100% backward compatibility with v1
- JSON Schema enables IDE autocomplete
- All new features expressible in DSL

## Open Questions

1. Support Python files for complex logic?
   - **Decision**: Defer to v3. YAML for config, Python for custom metrics.

2. How to version configs?
   - **Decision**: `version: "2"` at top, default to latest if missing

3. Allow mixing v1 and v2 syntax?
   - **Decision**: Yes, with warnings. Migrate incrementally.

## References

- [dbt YAML syntax](https://docs.getdbt.com/reference/dbt-jinja-functions)
- [GitHub Actions YAML](https://docs.github.com/en/actions/using-workflows/workflow-syntax-for-github-actions)
- [Kubernetes YAML patterns](https://kubernetes.io/docs/concepts/)
- [Soda Checks Language](https://docs.soda.io/soda-cl/soda-cl-overview.html)
