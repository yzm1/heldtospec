from pydantic import BaseModel

from quivra.lineage.models import EdgeType, LineageGraph, Node, NodeType


class ValidationIssue(BaseModel):
    type: str
    message: str
    severity: str  # "error", "warning"
    node_id: str | None = None


class ImpactAnalyzer:
    def __init__(self, graph: LineageGraph) -> None:
        self.graph = graph

    def get_dependencies(self, node_id: str) -> list[Node]:
        """
        Find all nodes that the given node depends on.
        e.g. Check -> Dataset. Check depends on Dataset.
        So we want downstream nodes (targets of outgoing edges).
        """
        return self._get_downstream_nodes(node_id)

    def validate(self, known_metrics: set[str] | None = None) -> list[ValidationIssue]:
        """Report the problems in this graph.

        `known_metrics` is the set of metric names the run will actually have
        available. Pass it and metric names get checked; leave it `None` and
        they do not, because the analyzer has no business guessing at a
        registry that a config's own `metric_packages` can extend. The CLI
        loads metrics with the same call the run makes and always passes it.
        """
        issues = []
        issues.extend(self._check_cycles())
        issues.extend(self._check_missing_datasets())
        if known_metrics is not None:
            issues.extend(self._check_unknown_metrics(known_metrics))
        issues.extend(self._check_unused_datasets())
        issues.extend(self._check_unused_columns())
        return issues

    def _check_missing_datasets(self) -> list[ValidationIssue]:
        """A check pointing at a dataset that is not defined.

        The builder drops the edge when the dataset is missing, so the check
        node simply floats free and nothing downstream notices. `quivra
        lineage validate` used to answer "No issues found" for a config the
        run then refused outright:

            ERROR Task 't2' references unknown data source 'NO_SUCH_DATASET'.
                  Defined data sources: ['sales'].

        Catching it here is the whole point of a pre-flight command.
        """
        defined = sorted(
            node.label
            for node in self.graph.nodes.values()
            if node.type == NodeType.DATASET
        )
        issues = []
        for node in self.graph.nodes.values():
            if node.type != NodeType.CHECK:
                continue
            dataset = node.metadata.get("dataset")
            if dataset is None or f"dataset:{dataset}" in self.graph.nodes:
                continue
            issues.append(
                ValidationIssue(
                    type="missing_dataset",
                    message=(
                        f"Check '{node.label}' references unknown data source "
                        f"'{dataset}'. Defined data sources: {defined}."
                    ),
                    severity="error",
                    node_id=node.id,
                )
            )
        return issues

    def _check_unknown_metrics(self, known_metrics: set[str]) -> list[ValidationIssue]:
        """A metric name that is not registered.

        Same failure as a missing dataset: the graph happily gains a node for
        any string, so a typo rendered as a perfectly ordinary metric and
        validation passed, while the run stopped on it.
        """
        issues = []
        for node in self.graph.nodes.values():
            if node.type != NodeType.METRIC or node.label in known_metrics:
                continue
            used_by = sorted(
                self.graph.nodes[e.source].label
                for e in self.graph.edges
                if e.target == node.id and e.source in self.graph.nodes
            )
            issues.append(
                ValidationIssue(
                    type="unknown_metric",
                    message=(
                        f"Metric '{node.label}' is not registered (used by: {used_by})."
                    ),
                    severity="error",
                    node_id=node.id,
                )
            )
        return issues

    def _check_cycles(self) -> list[ValidationIssue]:
        # Simple DFS for cycle detection
        visited: set[str] = set()
        recursion_stack: set[str] = set()
        issues: list[ValidationIssue] = []

        def dfs(node_id: str, path: list[str]) -> None:
            visited.add(node_id)
            recursion_stack.add(node_id)
            path.append(node_id)

            # Get children (targets of outgoing edges)
            children = [e.target for e in self.graph.edges if e.source == node_id]

            for child in children:
                if child not in visited:
                    dfs(child, path)
                elif child in recursion_stack:
                    # Cycle detected
                    cycle_path = " -> ".join(path[path.index(child) :] + [child])
                    issues.append(
                        ValidationIssue(
                            type="cycle_detected",
                            message=f"Circular dependency detected: {cycle_path}",
                            severity="error",
                            node_id=node_id,
                        )
                    )

            recursion_stack.remove(node_id)
            path.pop()

        for node_id in self.graph.nodes:
            if node_id not in visited:
                dfs(node_id, [])

        return issues

    def _check_unused_datasets(self) -> list[ValidationIssue]:
        issues = []
        for node in self.graph.nodes.values():
            if node.type == NodeType.DATASET:
                # Check if any Check or Column depends on this dataset
                # In our model: Check -> Dataset, Column -> Dataset
                # So we look for incoming edges to the Dataset
                incoming = [e for e in self.graph.edges if e.target == node.id]
                if not incoming:
                    issues.append(
                        ValidationIssue(
                            type="unused_dataset",
                            message=f"Dataset '{node.label}' is defined but has no checks or columns associated.",
                            severity="warning",
                            node_id=node.id,
                        )
                    )
        return issues

    def _check_unused_columns(self) -> list[ValidationIssue]:
        issues = []
        for node in self.graph.nodes.values():
            if node.type == NodeType.COLUMN:
                # Check if any Check depends on this column
                # In our model: Check -> Column
                # So we look for incoming edges to the Column
                incoming = [e for e in self.graph.edges if e.target == node.id]
                if not incoming:
                    issues.append(
                        ValidationIssue(
                            type="unused_column",
                            message=f"Column '{node.label}' is defined but has no checks.",
                            severity="warning",
                            node_id=node.id,
                        )
                    )
        return issues

    def get_impact_column(self, dataset: str, column: str) -> list[Node]:
        """
        Find all nodes that depend on a specific column.
        """
        col_id = f"column:{dataset}.{column}"
        return self._get_upstream_nodes(col_id)

    def get_impact_dataset(self, dataset: str) -> list[Node]:
        """
        Find all nodes that depend on a specific dataset.
        """
        ds_id = f"dataset:{dataset}"
        return self._get_upstream_nodes(ds_id)

    def get_impact_file(self, path: str) -> list[Node]:
        """
        Find all nodes that depend on a specific file.
        """
        # Try to find the file node. The ID format in builder is f"file:{path}"
        file_id = f"file:{path}"
        return self._get_upstream_nodes(file_id)

    def _get_upstream_nodes(self, node_id: str) -> list[Node]:
        """
        Helper to get all upstream nodes (dependents) from a given node ID.
        """
        if node_id not in self.graph.nodes:
            return []

        upstream_ids = self.graph.get_all_upstream(node_id)
        nodes = []
        for nid in upstream_ids:
            node = self.graph.get_node(nid)
            if node:
                nodes.append(node)
        return nodes

    def _get_downstream_nodes(self, node_id: str) -> list[Node]:
        """
        Helper to get all downstream nodes (dependencies) from a given node ID.
        """
        if node_id not in self.graph.nodes:
            return []

        downstream_ids = self.graph.get_all_downstream(node_id)
        nodes = []
        for nid in downstream_ids:
            node = self.graph.get_node(nid)
            if node:
                nodes.append(node)
        return nodes
