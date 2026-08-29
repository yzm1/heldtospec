from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, PrivateAttr


class NodeType(str, Enum):
    DATASET = "dataset"
    COLUMN = "column"
    CHECK = "check"
    METRIC = "metric"
    FILE = "file"
    DATABASE = "database"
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

    def __hash__(self) -> int:
        return hash(self.id)


class Edge(BaseModel):
    source: str
    target: str
    type: EdgeType
    metadata: dict[str, Any] = Field(default_factory=dict)


class LineageGraph(BaseModel):
    nodes: dict[str, Node] = Field(default_factory=dict)
    edges: list[Edge] = Field(default_factory=list)

    # (source, target, type) of every edge already in `edges`, so a repeated
    # add is O(1) instead of a scan. `_indexed` is how many of `edges` the set
    # accounts for; anything else - a graph constructed with `edges=[...]`, or
    # a caller appending directly - shows up as a mismatch and rebuilds.
    _edge_keys: set[tuple[str, str, str]] = PrivateAttr(default_factory=set)
    _indexed: int = PrivateAttr(default=0)

    def add_node(self, node: Node) -> None:
        self.nodes[node.id] = node

    def add_edge(self, edge: Edge) -> None:
        """Add an edge, ignoring one that is already there.

        Two declarations can mean the same edge - two column rules in one task
        both using `null_count` are one `check -uses-> metric` relationship,
        not two - and the renderers drew every copy. Nothing here distinguishes
        edges beyond source, target and type, so a repeat carries no
        information.
        """
        if self._indexed != len(self.edges):
            self._edge_keys = {(e.source, e.target, e.type.value) for e in self.edges}
            self._indexed = len(self.edges)
        key = (edge.source, edge.target, edge.type.value)
        if key in self._edge_keys:
            return
        self.edges.append(edge)
        self._edge_keys.add(key)
        self._indexed = len(self.edges)

    def get_node(self, node_id: str) -> Node | None:
        return self.nodes.get(node_id)

    def get_upstream(self, node_id: str) -> list[Node]:
        """Get the nodes that depend on this one (direct dependents).

        Edges run check -> dataset, so the *sources* of edges pointing at a
        node are the things that need it. This said the opposite in writing
        while returning exactly this; `analyzer.py` uses it correctly.
        """
        upstream_ids = {e.source for e in self.edges if e.target == node_id}
        return [self.nodes[uid] for uid in upstream_ids if uid in self.nodes]

    def get_downstream(self, node_id: str) -> list[Node]:
        """Get the nodes this one depends on (direct dependencies)."""
        downstream_ids = {e.target for e in self.edges if e.source == node_id}
        return [self.nodes[did] for did in downstream_ids if did in self.nodes]

    def get_all_upstream(self, node_id: str) -> set[str]:
        """Every node that transitively depends on this one."""
        visited: set[str] = set()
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
        """Every node this one transitively depends on."""
        visited: set[str] = set()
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
