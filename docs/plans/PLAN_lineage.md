# Plan: Lineage & Impact Analysis

## Overview

Track how data flows through Quivra configurations and answer questions like:
- "Which checks depend on this column?"
- "If I remove this dataset, what breaks?"
- "Show me all checks that validate customer data"

This provides visibility into validation dependencies and helps with maintenance.

## Goals

1. Build dependency graph from Quivra configs
2. Query impact of changes (column removal, schema changes)
3. Visualize data flow (Mermaid, DOT, interactive HTML)
4. Integrate with CI to warn about breaking changes

## Non-Goals

- Full data lineage (source → transform → destination)
- Runtime lineage (actual data flow at execution)
- Integration with external lineage tools (OpenLineage, Marquez)

## Dependency Types

| Dependency | Example |
|------------|---------|
| Check → Dataset | `orders_quality` depends on `orders` dataset |
| Check → Column | `customer_id_unique` depends on `customer_id` column |
| Check → Metric | `orders_quality` uses `completeness` metric |
| Dataset → File | `orders` loads from `s3://bucket/orders.parquet` |
| Check → Check | (future) `derived_check` depends on `base_check` passing |
| Contract → Dataset | `orders_contract` governs `orders` dataset |

## CLI Interface

```bash
# Build and display lineage graph
quivra lineage show --config config.yaml
quivra lineage show --config config.yaml --format mermaid > lineage.md
quivra lineage show --config config.yaml --format dot | dot -Tpng > lineage.png

# Impact analysis: What breaks if I change X?
quivra lineage impact --column orders.customer_id
quivra lineage impact --dataset orders
quivra lineage impact --file data/orders.parquet

# Reverse lookup: What does this check depend on?
quivra lineage deps --check orders_quality

# Search: Find all checks involving customer data
quivra lineage search --pattern "customer*"

# Validate config: Detect broken references
quivra lineage validate --config config.yaml
```

## Output Formats

### Mermaid (Default)
```mermaid
graph LR
    subgraph Datasets
        orders[orders.parquet]
        customers[customers.parquet]
    end
    
    subgraph Checks
        orders_quality[orders_quality]
        customer_fk[customer_fk_check]
    end
    
    orders --> orders_quality
    orders --> customer_fk
    customers --> customer_fk
    
    orders_quality -->|completeness| customer_id
    orders_quality -->|uniqueness| order_id
```

### DOT (Graphviz)
```dot
digraph lineage {
    rankdir=LR;
    node [shape=box];
    
    orders [label="orders.parquet"];
    customers [label="customers.parquet"];
    orders_quality [label="orders_quality" shape=ellipse];
    
    orders -> orders_quality;
    customers -> orders_quality;
}
```

### JSON (Machine-readable)
```json
{
  "nodes": [
    {"id": "dataset:orders", "type": "dataset", "name": "orders"},
    {"id": "check:orders_quality", "type": "check", "name": "orders_quality"},
    {"id": "column:orders.customer_id", "type": "column", "name": "customer_id"}
  ],
  "edges": [
    {"from": "dataset:orders", "to": "check:orders_quality", "type": "input"},
    {"from": "column:orders.customer_id", "to": "check:orders_quality", "type": "validates"}
  ]
}
```

### HTML (Interactive)
- D3.js or Cytoscape.js visualization
- Click nodes to see details
- Filter by type, search by name

## Architecture

```
src/quivra/lineage/
├── __init__.py
├── models.py          # Node, Edge, Graph models
├── builder.py         # Build graph from config
├── analyzer.py        # Impact analysis, search
├── renderers/
│   ├── mermaid.py
│   ├── dot.py
│   ├── json.py
│   └── html.py
└── cli.py             # CLI commands
```

## Impact Analysis Logic

```python
def impact_of_column_removal(graph: LineageGraph, column: str) -> ImpactReport:
    """Find all checks that would be affected by removing a column."""
    affected_checks = []
    
    # Direct dependencies
    for edge in graph.edges:
        if edge.source == f"column:{column}" and edge.target.startswith("check:"):
            affected_checks.append(edge.target)
    
    # Transitive dependencies (if checks depend on checks)
    affected_checks.extend(graph.transitive_dependents(affected_checks))
    
    return ImpactReport(
        column=column,
        affected_checks=affected_checks,
        severity="breaking" if affected_checks else "none"
    )
```

## Integration with Git/CI

```yaml
# .github/workflows/lineage.yml
- name: Check lineage impact
  run: |
    # Get changed files
    CHANGED=$(git diff --name-only HEAD~1)
    
    # Check impact of changes
    quivra lineage impact --files $CHANGED --fail-on-breaking
```

## Implementation Phases

### Phase 1: Graph Model (Must)
- Define Node, Edge, Graph data models
- Parse config into graph structure
- Unit tests for graph building

### Phase 2: Basic Visualization (Must)
- Mermaid renderer
- DOT renderer
- CLI: `quivra lineage show`

### Phase 3: Impact Analysis (Should)
- Column removal impact
- Dataset removal impact
- CLI: `quivra lineage impact`

### Phase 4: Search & Query (Should)
- Find checks by pattern
- Reverse dependency lookup
- CLI: `quivra lineage deps`, `quivra lineage search`

### Phase 5: Validation (Should)
- Detect broken references (missing datasets, columns)
- Circular dependency detection
- CLI: `quivra lineage validate`

### Phase 6: HTML Visualization (Could)
- Interactive graph
- Filter/search UI
- Export as standalone HTML

### Phase 7: CI Integration (Could)
- GitHub Action
- GitLab CI template
- Fail on breaking changes

## Success Metrics

- Graph builds in < 1s for 100 checks
- Impact analysis correctly identifies all affected checks
- Mermaid output renders correctly in GitHub/GitLab

## Open Questions

1. How deep to go with column-level lineage?
   - **Decision**: Track columns mentioned in config, not inferred from data

2. Should we track metric dependencies?
   - **Decision**: Yes, metrics are nodes in the graph

3. Interactive HTML - worth the complexity?
   - **Decision**: Could priority, focus on Mermaid/DOT first

## References

- [dbt docs](https://docs.getdbt.com/docs/collaborate/documentation) - lineage visualization
- [Mermaid Live Editor](https://mermaid.live/)
- [OpenLineage Spec](https://openlineage.io/)
