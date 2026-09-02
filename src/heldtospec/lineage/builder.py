from typing import Any

from heldtospec.config.models import DatabaseSource, DataSourceDefinition, RootConfig
from heldtospec.errors import _mask_credentials
from heldtospec.lineage.models import Edge, EdgeType, LineageGraph, Node, NodeType


class LineageBuilder:
    def __init__(self, config: RootConfig) -> None:
        self.config = config
        self.graph = LineageGraph()

    def build(self) -> LineageGraph:
        self._process_data_sources()
        self._process_analysis_tasks()
        return self.graph

    def _process_data_sources(self) -> None:
        for ds in self.config.data_sources:
            ds_node = Node(
                id=f"dataset:{ds.name}",
                type=NodeType.DATASET,
                label=ds.name,
                metadata={"definition": self._masked_definition(ds)},
            )
            self.graph.add_node(ds_node)

            for file_source in ds.files:
                # `hasattr(file_source, "path")` used to be the whole story,
                # with a comment saying "assuming FileSource for now" - so a
                # dataset backed by a DatabaseSource got no source node and no
                # edge at all. `lineage show` drew it hanging in mid-air and
                # `impact` could never answer what a database feeds.
                if isinstance(file_source, DatabaseSource):
                    source_node = self._database_node(file_source)
                else:
                    # `path` is documented as "File path or URL (s3://,
                    # http://)", and a URL carries a password as readily as a
                    # DSN does. `https://user:hunter2@host/data.csv` went into
                    # the label, and from there into the rendered diagram.
                    masked = _mask_credentials(file_source.path)
                    source_node = Node(
                        id=f"file:{masked}",
                        type=NodeType.FILE,
                        label=masked,
                        metadata={"alias": file_source.alias},
                    )
                self.graph.add_node(source_node)

                self.graph.add_edge(
                    Edge(
                        source=ds_node.id,
                        target=source_node.id,
                        type=EdgeType.LOADS_FROM,
                    )
                )

                # If columns are explicitly listed, add them
                if isinstance(file_source.cols, list):
                    for col in file_source.cols:
                        self._add_column_node(ds.name, col)

    @staticmethod
    def _masked_definition(ds: DataSourceDefinition) -> dict[str, Any]:
        """The source definition, with passwords taken out of every URI.

        Nothing in heldtospec reads this back today, but it is part of the graph
        model and it held `connection_uri` verbatim - so a graph dumped to
        JSON carried the warehouse password with it.
        """
        definition = ds.model_dump(mode="json")
        for entry in definition.get("files") or []:
            for key in ("path", "connection_uri"):
                if isinstance(entry.get(key), str):
                    entry[key] = _mask_credentials(entry[key])
        return dict(definition)

    @staticmethod
    def _database_node(source: DatabaseSource) -> Node:
        """A node for a database source, with the password taken out.

        A connection URI is exactly where a password lives, and lineage output
        is meant to be pasted into a PR or a wiki. `_mask_credentials` is the
        same helper `errors.py` and the ingest layer use.
        """
        masked = _mask_credentials(source.connection_uri)
        return Node(
            id=f"database:{masked}",
            type=NodeType.DATABASE,
            label=masked,
            metadata={"alias": source.alias, "query": source.query},
        )

    def _process_analysis_tasks(self) -> None:
        for task in self.config.analysis_tasks:
            check_id = f"check:{task.name}"
            check_node = Node(
                id=check_id,
                type=NodeType.CHECK,
                label=task.name,
                # `dataset` is recorded even when it does not resolve - that
                # is exactly the case `_check_missing_datasets` needs to see,
                # and the edge below is not added for it.
                metadata={"scope": task.scope, "dataset": task.data_source_name},
            )
            self.graph.add_node(check_node)

            # Link to Dataset
            ds_id = f"dataset:{task.data_source_name}"
            if self.graph.get_node(ds_id):
                self.graph.add_edge(
                    Edge(source=check_id, target=ds_id, type=EdgeType.DEPENDS_ON)
                )

            # Link to Metrics (default_metrics)
            for metric in task.default_metrics:
                metric_name = metric if isinstance(metric, str) else metric.name
                self._add_metric_dependency(check_id, metric_name)

            # Link to Columns (column_metrics)
            for col_rule in task.column_metrics:
                for col in col_rule.cols:
                    col_node_id = self._add_column_node(task.data_source_name, col)
                    self.graph.add_edge(
                        Edge(
                            source=check_id,
                            target=col_node_id,
                            type=EdgeType.DEPENDS_ON,
                        )
                    )

                for metric in col_rule.metrics:
                    metric_name = metric if isinstance(metric, str) else metric.name
                    self._add_metric_dependency(check_id, metric_name)

            # There is deliberately no second pass over `task.columns` here.
            # `AnalysisTask`'s own validator folds that shorthand into
            # `column_metrics` (and dedupes while doing it), so walking both
            # visited every shorthand declaration twice: a task with
            # `columns: {a: [null_count], b: [null_count]}` produced 12 edges
            # where 6 are the truth, including four identical
            # `check:t1 -uses-> metric:null_count`, and the diagram drew every
            # one of them.

    def _add_column_node(self, dataset_name: str, column_name: str) -> str:
        col_id = f"column:{dataset_name}.{column_name}"
        if not self.graph.get_node(col_id):
            col_node = Node(
                id=col_id,
                type=NodeType.COLUMN,
                label=f"{dataset_name}.{column_name}",
                metadata={"dataset": dataset_name, "column": column_name},
            )
            self.graph.add_node(col_node)

            # Link column to dataset
            ds_id = f"dataset:{dataset_name}"
            if self.graph.get_node(ds_id):
                self.graph.add_edge(
                    Edge(
                        source=col_id,
                        target=ds_id,
                        type=EdgeType.DEPENDS_ON,  # Column depends on Dataset existence
                    )
                )
        return col_id

    def _add_metric_dependency(self, check_id: str, metric_name: str) -> None:
        metric_id = f"metric:{metric_name}"
        if not self.graph.get_node(metric_id):
            metric_node = Node(id=metric_id, type=NodeType.METRIC, label=metric_name)
            self.graph.add_node(metric_node)

        self.graph.add_edge(Edge(source=check_id, target=metric_id, type=EdgeType.USES))
