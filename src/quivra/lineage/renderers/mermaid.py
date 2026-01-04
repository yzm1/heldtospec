from typing import Dict, List

from quivra.lineage.models import EdgeType, LineageGraph, NodeType


class MermaidRenderer:
    def __init__(self, graph: LineageGraph):
        self.graph = graph

    def render(self, orientation: str = "LR") -> str:
        lines = [f"graph {orientation}"]

        # Group nodes by type
        nodes_by_type: dict[NodeType, list[str]] = {}
        for node in self.graph.nodes.values():
            if node.type not in nodes_by_type:
                nodes_by_type[node.type] = []
            nodes_by_type[node.type].append(node.id)

        # Render subgraphs
        for node_type, node_ids in nodes_by_type.items():
            lines.append(f"    subgraph {node_type.value.title()}s")
            for node_id in node_ids:
                node = self.graph.nodes[node_id]
                safe_id = self._safe_id(node.id)
                # Different shapes for different types
                if node.type == NodeType.DATASET:
                    shape = f"[({node.label})]"  # Database cylinder
                elif node.type == NodeType.CHECK:
                    shape = f"[{node.label}]"  # Rect
                elif node.type == NodeType.COLUMN:
                    shape = f"([ {node.label} ])"  # Rounded rect
                elif node.type == NodeType.METRIC:
                    shape = f"{{ {node.label} }}"  # Hexagon-ish (actually rhombus)
                elif node.type == NodeType.FILE:
                    shape = f"[[ {node.label} ]]"  # Subroutine shape
                else:
                    shape = f"[{node.label}]"

                lines.append(f"        {safe_id}{shape}")
            lines.append("    end")

        # Render edges
        for edge in self.graph.edges:
            source_safe = self._safe_id(edge.source)
            target_safe = self._safe_id(edge.target)

            arrow = "-->"
            if edge.type == EdgeType.DEPENDS_ON:
                arrow = "-.->"  # Dotted
            elif edge.type == EdgeType.USES:
                arrow = "-- uses -->"
            elif edge.type == EdgeType.LOADS_FROM:
                arrow = "== loads ==>"

            lines.append(f"    {source_safe} {arrow} {target_safe}")

        return "\n".join(lines)

    def _safe_id(self, original_id: str) -> str:
        # Replace non-alphanumeric chars with underscore
        return "".join(c if c.isalnum() else "_" for c in original_id)
