# Cross-Table Validation: Option I - Global Relationships Block

## Overview

Option I introduces a top-level `relationships:` block that declares table relationships once, making them available to all analysis tasks. This mirrors the ERD/schema approach and is ideal for projects with well-defined data models.

## Motivation

In many data warehouses and lakes:
- Table relationships are stable and well-known
- The same FK→PK relationship is validated in multiple contexts
- Teams want a single source of truth for the data model
- Schema documentation should match validation config

Option I provides a centralized place to define these relationships.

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

# NEW: Global relationship definitions
relationships:
  - name: order_customer
    from:
      table: orders
      column: customer_id
    to:
      table: customers
      column: id
    cardinality: many_to_one    # optional, for validation

  - name: order_product
    from:
      table: order_items
      column: product_id
    to:
      table: products
      column: id
    cardinality: many_to_one

  - name: order_items_parent
    from:
      table: order_items
      column: order_id
    to:
      table: orders
      column: id
    cardinality: many_to_one

analysis_tasks:
  - name: validate_orders
    dataset: orders
    scope: table
    
    # Metrics automatically have access to related tables via relationships
    table:
      - referential_integrity    # validates all FKs defined in relationships
      - join_cardinality         # verifies cardinality matches declaration
```

### Star Schema Example

```yaml
relationships:
  # Fact → Dimension relationships
  - name: sales_customer
    from: { table: fact_sales, column: customer_id }
    to: { table: dim_customers, column: id }
    cardinality: many_to_one

  - name: sales_product
    from: { table: fact_sales, column: product_id }
    to: { table: dim_products, column: id }
    cardinality: many_to_one

  - name: sales_time
    from: { table: fact_sales, column: time_id }
    to: { table: dim_time, column: id }
    cardinality: many_to_one

  - name: sales_geography
    from: { table: fact_sales, column: geo_id }
    to: { table: dim_geography, column: id }
    cardinality: many_to_one

  - name: sales_promotion
    from: { table: fact_sales, column: promo_id }
    to: { table: dim_promotions, column: id }
    cardinality: many_to_one

analysis_tasks:
  - name: validate_star_schema
    dataset: fact_sales
    scope: table
    table:
      - name: all_relationships_valid
        # Automatically checks all relationships where from.table = fact_sales
      - name: dimension_coverage
        # Reports what % of each dimension is used
```

### Model Changes

```python
# src/quivra/config/models.py

class RelationshipEndpoint(BaseModel):
    """One side of a relationship."""
    table: str
    column: str
    

class Relationship(BaseModel):
    """A named relationship between two tables."""
    name: str
    from_: RelationshipEndpoint = Field(alias="from")
    to: RelationshipEndpoint
    cardinality: Literal[
        "one_to_one", 
        "one_to_many", 
        "many_to_one", 
        "many_to_many"
    ] | None = None
    description: str | None = None
    
    model_config = ConfigDict(populate_by_name=True)


class RootConfig(BaseModel):
    data_sources: list[DataSourceDefinition] = Field(...)
    
    # NEW: Global relationship definitions
    relationships: list[Relationship] = Field(
        default_factory=list,
        description="Table relationships for cross-table validation"
    )
    
    analysis_tasks: list[AnalysisTask] = Field(...)
    metric_packages: list[str] = Field(default_factory=list)
```

### Relationship Registry

```python
# src/quivra/relationships.py

from dataclasses import dataclass
import polars as pl

@dataclass
class ResolvedRelationship:
    """A relationship with loaded LazyFrames."""
    name: str
    from_table: str
    from_column: str
    from_df: pl.LazyFrame
    to_table: str
    to_column: str
    to_df: pl.LazyFrame
    cardinality: str | None


class RelationshipRegistry:
    """Holds all relationships and provides lookup methods."""
    
    def __init__(
        self, 
        relationships: list[Relationship],
        data_sources: dict[str, pl.LazyFrame]
    ):
        self._relationships = relationships
        self._data_sources = data_sources
        self._by_name: dict[str, Relationship] = {r.name: r for r in relationships}
        self._by_from_table: dict[str, list[Relationship]] = {}
        self._by_to_table: dict[str, list[Relationship]] = {}
        
        for r in relationships:
            self._by_from_table.setdefault(r.from_.table, []).append(r)
            self._by_to_table.setdefault(r.to.table, []).append(r)
    
    def get_by_name(self, name: str) -> ResolvedRelationship | None:
        """Get a relationship by name with resolved DataFrames."""
        rel = self._by_name.get(name)
        if not rel:
            return None
        return self._resolve(rel)
    
    def get_outgoing(self, table: str) -> list[ResolvedRelationship]:
        """Get all relationships where table is the 'from' side (FK holder)."""
        return [self._resolve(r) for r in self._by_from_table.get(table, [])]
    
    def get_incoming(self, table: str) -> list[ResolvedRelationship]:
        """Get all relationships where table is the 'to' side (PK holder)."""
        return [self._resolve(r) for r in self._by_to_table.get(table, [])]
    
    def get_related_tables(self, table: str) -> set[str]:
        """Get all tables related to this table."""
        related = set()
        for r in self._by_from_table.get(table, []):
            related.add(r.to.table)
        for r in self._by_to_table.get(table, []):
            related.add(r.from_.table)
        return related
    
    def _resolve(self, rel: Relationship) -> ResolvedRelationship:
        return ResolvedRelationship(
            name=rel.name,
            from_table=rel.from_.table,
            from_column=rel.from_.column,
            from_df=self._data_sources[rel.from_.table],
            to_table=rel.to.table,
            to_column=rel.to.column,
            to_df=self._data_sources[rel.to.table],
            cardinality=rel.cardinality,
        )
```

### Metric Signature

Metrics receive the relationship registry:

```python
# src/metrics/cross_table.py

def referential_integrity(
    df: pl.LazyFrame,
    column: str | None = None,
    relationships: RelationshipRegistry | None = None,
    relationship_name: str | None = None,  # Optional: validate specific relationship
) -> MetricResult:
    """Validate referential integrity for all or specific relationships."""
    
    if relationships is None:
        return MetricResult(
            value=None,
            error="No relationships defined. Add a 'relationships:' block to config."
        )
    
    # Get current table name from context
    current_table = df.collect_schema().get("_quivra_source")  # metadata
    
    # Validate specific relationship or all outgoing from this table
    if relationship_name:
        rels = [relationships.get_by_name(relationship_name)]
    else:
        rels = relationships.get_outgoing(current_table)
    
    results = []
    all_valid = True
    
    for rel in rels:
        if rel is None:
            continue
            
        # Anti-join to find orphans
        orphans = rel.from_df.join(
            rel.to_df.select(pl.col(rel.to_column)).unique(),
            left_on=rel.from_column,
            right_on=rel.to_column,
            how="anti"
        )
        
        orphan_count = orphans.select(pl.count()).collect().item()
        total = rel.from_df.select(pl.count()).collect().item()
        
        is_valid = orphan_count == 0
        all_valid = all_valid and is_valid
        
        results.append({
            "relationship": rel.name,
            "from": f"{rel.from_table}.{rel.from_column}",
            "to": f"{rel.to_table}.{rel.to_column}",
            "orphan_count": orphan_count,
            "total_rows": total,
            "valid": is_valid,
        })
    
    return MetricResult(
        value=1.0 if all_valid else 0.0,
        details={"relationships": results},
        passed=all_valid,
    )


def join_cardinality(
    df: pl.LazyFrame,
    relationships: RelationshipRegistry | None = None,
) -> MetricResult:
    """Verify that actual cardinality matches declared cardinality."""
    
    if relationships is None:
        return MetricResult(value=None, error="No relationships defined.")
    
    current_table = df.collect_schema().get("_quivra_source")
    rels = relationships.get_outgoing(current_table)
    
    results = []
    all_match = True
    
    for rel in rels:
        if rel.cardinality is None:
            continue  # No expectation declared
        
        # Detect actual cardinality
        actual = _detect_cardinality(rel.from_df, rel.from_column, 
                                     rel.to_df, rel.to_column)
        
        matches = actual == rel.cardinality
        all_match = all_match and matches
        
        results.append({
            "relationship": rel.name,
            "expected": rel.cardinality,
            "actual": actual,
            "matches": matches,
        })
    
    return MetricResult(
        value=1.0 if all_match else 0.0,
        details={"cardinality_checks": results},
        passed=all_match,
    )
```

### Validation at Parse Time

```python
# src/quivra/config/validation.py

def validate_relationships(config: RootConfig) -> list[str]:
    """Validate all relationships reference valid tables."""
    errors = []
    source_names = {ds.name for ds in config.data_sources}
    
    for rel in config.relationships:
        if rel.from_.table not in source_names:
            errors.append(
                f"Relationship '{rel.name}': from.table '{rel.from_.table}' "
                f"not found in data_sources."
            )
        if rel.to.table not in source_names:
            errors.append(
                f"Relationship '{rel.name}': to.table '{rel.to.table}' "
                f"not found in data_sources."
            )
    
    # Check for duplicate relationship names
    names = [r.name for r in config.relationships]
    duplicates = [n for n in names if names.count(n) > 1]
    if duplicates:
        errors.append(f"Duplicate relationship names: {set(duplicates)}")
    
    return errors
```

### Lineage Integration

The relationships block naturally feeds into lineage visualization:

```python
# src/quivra/lineage/builder.py

def build_lineage_from_relationships(config: RootConfig) -> LineageGraph:
    """Build lineage graph from declared relationships."""
    graph = LineageGraph()
    
    for ds in config.data_sources:
        graph.add_node(Node(
            id=ds.name,
            type="table",
            label=ds.name,
        ))
    
    for rel in config.relationships:
        graph.add_edge(Edge(
            source=rel.from_.table,
            target=rel.to.table,
            label=f"{rel.from_.column} → {rel.to.column}",
            metadata={
                "relationship": rel.name,
                "cardinality": rel.cardinality,
            }
        ))
    
    return graph
```

### Auto-Generate `quivra relationship diagram`

```bash
$ quivra relationship diagram --format mermaid

erDiagram
    orders ||--o{ order_items : has
    orders }o--|| customers : belongs_to
    order_items }o--|| products : contains
    
    orders {
        int id PK
        int customer_id FK
        date order_date
    }
    
    customers {
        int id PK
        string name
    }
```

## Data Flow

```
┌─────────────────────────────────────────────────────────────┐
│                        Config Load                          │
├─────────────────────────────────────────────────────────────┤
│ 1. Parse YAML including relationships block                 │
│ 2. Validate all table references exist                      │
│ 3. Build RootConfig with relationships                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────┐
│                      Pipeline Run                           │
├─────────────────────────────────────────────────────────────┤
│ 1. Load all data sources → Dict[str, LazyFrame]             │
│ 2. Build RelationshipRegistry from config + data            │
│ 3. For each analysis_task:                                  │
│    a. Get primary df                                        │
│    b. Pass RelationshipRegistry to metrics that need it     │
│    c. Metrics can query related tables via registry         │
└─────────────────────────────────────────────────────────────┘
```

## Comparison with Option H

| Aspect | Option H (Task References) | Option I (Global Relationships) |
|--------|---------------------------|--------------------------------|
| **Scope** | Per-task | Global |
| **Reusability** | Declare per task | Declare once, use everywhere |
| **Verbosity** | More in multi-task | Less overall |
| **Explicitness** | Task shows its deps | Must look at relationships block |
| **ERD alignment** | No | Yes - matches data model |
| **Lineage** | Must aggregate | Direct mapping |
| **Simple case** | Lightweight | Slightly heavier setup |
| **Complex case** | Scales but verbose | Scales cleanly |

## Metrics Enabled

All cross-table metrics from Option H, plus:

- `all_relationships_valid` - validate all FKs for a table at once
- `relationship_diagram` - output Mermaid/GraphViz of data model
- `unused_dimensions` - which dimension values have no facts
- `relationship_stats` - cardinality stats for each relationship

## CLI Commands

```bash
# List all relationships
quivra relationship list

# Validate relationships exist
quivra relationship validate

# Generate ERD diagram
quivra relationship diagram --format mermaid > erd.md
quivra relationship diagram --format dot | dot -Tpng > erd.png

# Check a specific relationship
quivra relationship check order_customer --verbose
```

## Error Messages

### Config Validation
```
ConfigError: Relationship 'order_customer' references unknown table.

  from:
    table: orders        ✓ (found)
    column: customer_id
  to:
    table: cusotmers     ✗ (not found)
    column: id

Available data sources: ['customers', 'orders', 'products']

Did you mean: 'customers'?
```

### Runtime
```
Relationship 'order_customer' cardinality mismatch:
  Expected: one_to_one
  Actual:   many_to_one
  
  Customer 'C001' has 5 orders (expected max 1)
  Customer 'C002' has 3 orders (expected max 1)
  ... and 12 more violations
```

## Migration Path

1. Existing configs continue to work (no relationships block)
2. Add `relationships:` block when needed
3. Cross-table metrics become available
4. Option H `references:` can coexist (task-specific overrides)

## Pros

- **Single source of truth**: Relationships defined once
- **ERD alignment**: Config mirrors data model documentation
- **Lineage ready**: Direct mapping to lineage graph
- **Less repetition**: One definition, many uses
- **Auto-discovery**: Metrics can find all related tables

## Cons

- **More upfront work**: Must define all relationships before using
- **Implicit context**: Task doesn't show which tables it uses
- **All-or-nothing loading**: Must load all related tables even if unused

## Hybrid Approach

Option H and I can coexist:

```yaml
# Global relationships (shared across tasks)
relationships:
  - name: order_customer
    from: { table: orders, column: customer_id }
    to: { table: customers, column: id }

analysis_tasks:
  - name: validate_orders
    dataset: orders
    
    # Task-specific references (supplements global)
    references:
      special_lookup: temp_lookup_table
    
    table:
      - referential_integrity   # uses global relationships
      - custom_lookup_check     # uses task references
```

## Implementation Tasks

See TASK_TRACKER.md for detailed breakdown.

## Open Questions

1. Should relationships support composite keys (`columns: [col1, col2]`)?
2. Should we support self-referential relationships (parent_id → id)?
3. Should cardinality be validated at config time (static analysis)?
4. Integration with dbt `relationships` test syntax?

## Decision

Option I is more powerful for data warehouse scenarios. Recommend implementing Option H first (simpler), then layering Option I for teams with complex data models.
