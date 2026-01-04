# Lineage & Impact Analysis

Quivra provides tools to visualize and analyze the dependencies within your data quality pipeline. This helps you understand how datasets, checks, columns, and metrics are interconnected.

## Concepts

The lineage graph consists of the following node types:
- **Dataset**: A logical dataset defined in `data_sources`.
- **File**: A physical file loaded by a dataset.
- **Check**: An analysis task (validation rule).
- **Column**: A specific column in a dataset.
- **Metric**: A metric function (e.g., `row_count`, `min`, `max`).

Edges represent relationships:
- **LOADS_FROM**: Dataset loads data from a File.
- **DEPENDS_ON**: Check depends on a Dataset or Column.
- **USES**: Check uses a Metric.

## CLI Commands

### Show Lineage

Generate a visual representation of the dependency graph.

```bash
quivra lineage show --config config.yaml
```

**Options:**
- `--format`: Output format. Choices: `mermaid` (default), `dot`.
- `--orientation`: Graph orientation. Default: `LR` (Left-to-Right).

### Examples

**Generate Mermaid graph (Markdown compatible):**
```bash
quivra lineage show -c config.yaml --format mermaid
```

**Generate PNG using Graphviz (requires `dot` installed):**
```bash
quivra lineage show -c config.yaml --format dot | dot -Tpng > lineage.png
```

## Integration

You can embed the Mermaid output directly into your documentation (e.g., GitHub READMEs) to keep your data quality architecture visible and up-to-date.
