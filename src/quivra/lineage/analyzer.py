from typing import Dict, List, Optional, Set

from quivra.lineage.models import LineageGraph, Node, NodeType


class ImpactAnalyzer:
    def __init__(self, graph: LineageGraph):
        self.graph = graph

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

    def get_dependency_chain(self, node_id: str) -> list[str]:
        """
        Get the chain of dependencies for a node (upstream).
        """
        # This is for 'deps' command later, but good to have.
        return list(self.graph.get_all_upstream(node_id))
