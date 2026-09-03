# Lineage & impact analysis

HeldToSpec provides tools to visualize and analyze the dependencies within your data quality pipeline. This helps you understand how datasets, checks, columns, and metrics are interconnected.

## Concepts

The lineage graph consists of the following node types:
- **Dataset**: A logical dataset defined in `sources`.
- **File**: A physical file loaded by a dataset.
- **Database**: A masked database connection used by a dataset.
- **Check**: An analysis task (validation rule).
- **Column**: A specific column in a dataset.
- **Metric**: A metric function (e.g., `row_count`, `min`, `max`).

Edges represent relationships:
- **LOADS_FROM**: Dataset loads data from a File.
- **DEPENDS_ON**: Check depends on a Dataset or Column.
- **USES**: Check uses a Metric.

## CLI commands

### Show lineage

Generate a visual representation of the dependency graph.

```bash
heldtospec lineage show --config config.yaml
```

**Options:**
- `--format`: Output format. Choices: `mermaid` (default), `dot`.
- `--orientation`: Graph orientation. Default: `LR` (Left-to-Right).

**Examples:**

Generate Mermaid graph (Markdown compatible):
```bash
heldtospec lineage show -c config.yaml --format mermaid
```

Generate PNG using Graphviz (requires `dot` installed):
```bash
heldtospec lineage show -c config.yaml --format dot | dot -Tpng > lineage.png
```

### Impact analysis

Analyze what downstream components would be affected by changes to a source.

**Check impact of removing/changing a column:**
```bash
heldtospec lineage impact -c config.yaml --column orders.amount
```

**Check impact of removing a dataset:**
```bash
heldtospec lineage impact -c config.yaml --dataset orders
```

**Check impact of removing a source file:**
```bash
heldtospec lineage impact -c config.yaml --file data/orders.csv
```

### Dependency lookup

Trace upstream dependencies for a specific check. Useful for debugging why a check is running or what data it needs.

```bash
heldtospec lineage deps -c config.yaml --check validate_revenue
```

### Validate graph

Check the lineage graph for cycles, missing datasets, unknown metrics, and
unused dataset/column nodes.

```bash
heldtospec lineage validate -c config.yaml
```
This validates relationships declared by the configuration; it does not load
the data to compare column nodes with a physical file schema.

## Integration

You can embed the Mermaid output directly into your documentation (e.g., GitHub READMEs) to keep your data quality architecture visible and up-to-date.
