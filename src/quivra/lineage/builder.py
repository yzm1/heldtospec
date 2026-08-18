from typing import List, Union

from quivra.config.models import ParameterizedMetric, RootConfig
from quivra.lineage.models import Edge, EdgeType, LineageGraph, Node, NodeType


class LineageBuilder:
    def __init__(self, config: RootConfig):
        self.config = config
        self.graph = LineageGraph()

    def build(self) -> LineageGraph:
        self._process_data_sources()
        self._process_analysis_tasks()
        return self.graph

    def _process_data_sources(self):
        for ds in self.config.data_sources:
            ds_node = Node(
                id=f"dataset:{ds.name}",
                type=NodeType.DATASET,
                label=ds.name,
                metadata={"definition": ds.model_dump(mode="json")},
            )
            self.graph.add_node(ds_node)

            for file_source in ds.files:
                # Handle both FileSource and DatabaseSource (though DatabaseSource doesn't have path)
                # Assuming FileSource for now based on 'path' attribute access
                if hasattr(file_source, "path"):
                    file_id = f"file:{file_source.path}"
                    file_node = Node(
                        id=file_id,
                        type=NodeType.FILE,
                        label=file_source.path,
                        metadata={"alias": file_source.alias},
                    )
                    self.graph.add_node(file_node)

                    self.graph.add_edge(
                        Edge(
                            source=ds_node.id,
                            target=file_node.id,
                            type=EdgeType.LOADS_FROM,
                        )
                    )

                    # If columns are explicitly listed, add them
                    if isinstance(file_source.cols, list):
                        for col in file_source.cols:
                            self._add_column_node(ds.name, col)

    def _process_analysis_tasks(self):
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

            # Link to Columns (columns dict shorthand)
            if task.columns:
                for col, metrics in task.columns.items():
                    col_node_id = self._add_column_node(task.data_source_name, col)
                    self.graph.add_edge(
                        Edge(
                            source=check_id,
                            target=col_node_id,
                            type=EdgeType.DEPENDS_ON,
                        )
                    )
                    for metric in metrics:
                        metric_name = metric if isinstance(metric, str) else metric.name
                        self._add_metric_dependency(check_id, metric_name)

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

    def _add_metric_dependency(self, check_id: str, metric_name: str):
        metric_id = f"metric:{metric_name}"
        if not self.graph.get_node(metric_id):
            metric_node = Node(id=metric_id, type=NodeType.METRIC, label=metric_name)
            self.graph.add_node(metric_node)

        self.graph.add_edge(Edge(source=check_id, target=metric_id, type=EdgeType.USES))
