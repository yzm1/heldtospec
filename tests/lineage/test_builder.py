import pytest

from quivra.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
)
from quivra.lineage.builder import LineageBuilder
from quivra.lineage.models import EdgeType, NodeType


def test_builder_basic():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["col1", "col2"])],
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check1", dataset="ds1", scope="table", checks=["row_count"]
            )
        ],
    )

    builder = LineageBuilder(config)
    graph = builder.build()

    # Check Nodes
    assert "dataset:ds1" in graph.nodes
    assert graph.nodes["dataset:ds1"].type == NodeType.DATASET

    assert "file:data.csv" in graph.nodes
    assert graph.nodes["file:data.csv"].type == NodeType.FILE

    assert "column:ds1.col1" in graph.nodes
    assert graph.nodes["column:ds1.col1"].type == NodeType.COLUMN

    assert "check:check1" in graph.nodes
    assert graph.nodes["check:check1"].type == NodeType.CHECK

    assert "metric:row_count" in graph.nodes
    assert graph.nodes["metric:row_count"].type == NodeType.METRIC

    # Check Edges
    # Dataset -> File
    assert any(
        e.source == "dataset:ds1"
        and e.target == "file:data.csv"
        and e.type == EdgeType.LOADS_FROM
        for e in graph.edges
    )

    # Column -> Dataset
    assert any(
        e.source == "column:ds1.col1"
        and e.target == "dataset:ds1"
        and e.type == EdgeType.DEPENDS_ON
        for e in graph.edges
    )

    # Check -> Dataset
    assert any(
        e.source == "check:check1"
        and e.target == "dataset:ds1"
        and e.type == EdgeType.DEPENDS_ON
        for e in graph.edges
    )

    # Check -> Metric
    assert any(
        e.source == "check:check1"
        and e.target == "metric:row_count"
        and e.type == EdgeType.USES
        for e in graph.edges
    )


def test_builder_column_checks():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1", files=[FileSource(alias="f1", path="data.csv")]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="check_cols",
                dataset="ds1",
                scope="each_column",
                columns={"colA": ["min", "max"]},
            )
        ],
    )

    builder = LineageBuilder(config)
    graph = builder.build()

    assert "column:ds1.colA" in graph.nodes
    assert "metric:min" in graph.nodes
    assert "metric:max" in graph.nodes

    # Check -> Column
    assert any(
        e.source == "check:check_cols"
        and e.target == "column:ds1.colA"
        and e.type == EdgeType.DEPENDS_ON
        for e in graph.edges
    )

    # Check -> Metric
    assert any(
        e.source == "check:check_cols"
        and e.target == "metric:min"
        and e.type == EdgeType.USES
        for e in graph.edges
    )
