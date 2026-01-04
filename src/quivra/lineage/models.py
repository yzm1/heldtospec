from enum import Enum
from typing import Any, Dict, List, Optional, Set

from pydantic import BaseModel, Field


class NodeType(str, Enum):
    DATASET = "dataset"
    COLUMN = "column"
    CHECK = "check"
    METRIC = "metric"
    FILE = "file"
    CONTRACT = "contract"


class EdgeType(str, Enum):
    DEPENDS_ON = "depends_on"
    USES = "uses"
    GOVERNS = "governs"
    LOADS_FROM = "loads_from"
    VALIDATES = "validates"


class Node(BaseModel):
    id: str
    type: NodeType
    label: str
    metadata: dict[str, Any] = Field(default_factory=dict)

    def __hash__(self):
        return hash(self.id)


class Edge(BaseModel):
    source: str
    target: str
    type: EdgeType
    metadata: dict[str, Any] = Field(default_factory=dict)


class LineageGraph(BaseModel):
    nodes: dict[str, Node] = Field(default_factory=dict)
    edges: list[Edge] = Field(default_factory=list)

    def add_node(self, node: Node):
        self.nodes[node.id] = node

    def add_edge(self, edge: Edge):
        self.edges.append(edge)

    def get_node(self, node_id: str) -> Node | None:
        return self.nodes.get(node_id)

    def get_upstream(self, node_id: str) -> list[Node]:
        """Get nodes that the given node depends on (direct parents)."""
        upstream_ids = {e.source for e in self.edges if e.target == node_id}
        return [self.nodes[uid] for uid in upstream_ids if uid in self.nodes]

    def get_downstream(self, node_id: str) -> list[Node]:
        """Get nodes that depend on the given node (direct children)."""
        downstream_ids = {e.target for e in self.edges if e.source == node_id}
        return [self.nodes[did] for did in downstream_ids if did in self.nodes]

    def get_all_upstream(self, node_id: str) -> set[str]:
        """Get all recursive upstream dependencies."""
        visited = set()
        queue = [node_id]
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            parents = [e.source for e in self.edges if e.target == current]
            queue.extend(parents)

        visited.discard(node_id)  # Remove self
        return visited

    def get_all_downstream(self, node_id: str) -> set[str]:
        """Get all recursive downstream dependents."""
        visited = set()
        queue = [node_id]
        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)
            children = [e.target for e in self.edges if e.source == current]
            queue.extend(children)

        visited.discard(node_id)  # Remove self
        return visited
