from quivra.lineage.models import EdgeType, LineageGraph, NodeType


class DotRenderer:
    def __init__(self, graph: LineageGraph):
        self.graph = graph

    def render(self, rankdir: str = "LR") -> str:
        lines = ["digraph lineage {"]
        lines.append(f"    rankdir={rankdir};")
        lines.append('    node [fontname="Helvetica"];')
        lines.append('    edge [fontname="Helvetica"];')

        # Render nodes
        for node in self.graph.nodes.values():
            safe_id = self._safe_id(node.id)

            attrs = [f'label="{node.label}"']

            if node.type == NodeType.DATASET:
                attrs.append('shape="cylinder"')
                attrs.append('style="filled"')
                attrs.append('fillcolor="#e1f5fe"')
            elif node.type == NodeType.CHECK:
                attrs.append('shape="box"')
                attrs.append('style="filled"')
                attrs.append('fillcolor="#fff9c4"')
            elif node.type == NodeType.COLUMN:
                attrs.append('shape="ellipse"')
            elif node.type == NodeType.METRIC:
                attrs.append('shape="hexagon"')
                attrs.append('style="filled"')
                attrs.append('fillcolor="#f3e5f5"')
            elif node.type == NodeType.FILE:
                attrs.append('shape="folder"')

            lines.append(f"    {safe_id} [{', '.join(attrs)}];")

        # Render edges
        for edge in self.graph.edges:
            source_safe = self._safe_id(edge.source)
            target_safe = self._safe_id(edge.target)

            attrs = []
            if edge.type == EdgeType.DEPENDS_ON:
                attrs.append('style="dashed"')
            elif edge.type == EdgeType.USES:
                attrs.append('label="uses"')
                attrs.append("fontsize=10")
            elif edge.type == EdgeType.LOADS_FROM:
                attrs.append("penwidth=2")

            attr_str = f" [{', '.join(attrs)}]" if attrs else ""
            lines.append(f"    {source_safe} -> {target_safe}{attr_str};")

        lines.append("}")
        return "\n".join(lines)

    def _safe_id(self, original_id: str) -> str:
        # Replace non-alphanumeric chars with underscore, ensure it starts with letter if needed
        safe = "".join(c if c.isalnum() else "_" for c in original_id)
        if safe and safe[0].isdigit():
            safe = "_" + safe
        return safe
