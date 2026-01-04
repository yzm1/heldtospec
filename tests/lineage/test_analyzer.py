import pytest

from quivra.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
)
from quivra.lineage.analyzer import ImpactAnalyzer
from quivra.lineage.builder import LineageBuilder
from quivra.lineage.models import NodeType


@pytest.fixture
def sample_graph():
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
            ),
            AnalysisTask(
                name="check2",
                dataset="ds1",
                scope="each_column",
                columns={"col1": ["min"]},
            ),
        ],
    )
    builder = LineageBuilder(config)
    return builder.build()


def test_impact_dataset(sample_graph):
    analyzer = ImpactAnalyzer(sample_graph)
    impact = analyzer.get_impact_dataset("ds1")

    # Should affect check1, check2, col1, col2, and metrics
    impact_ids = {n.id for n in impact}

    assert "check:check1" in impact_ids
    assert "check:check2" in impact_ids
    assert "column:ds1.col1" in impact_ids
    assert (
        "column:ds1.col2" in impact_ids
    )  # Because cols are listed in FileSource, they are nodes

    # Metrics are used by checks, so they are downstream of checks
    # They are NOT impacted by dataset removal (they are just definitions)
    assert "metric:row_count" not in impact_ids
    assert "metric:min" not in impact_ids


def test_impact_column(sample_graph):
    analyzer = ImpactAnalyzer(sample_graph)
    impact = analyzer.get_impact_column("ds1", "col1")

    impact_ids = {n.id for n in impact}

    # check2 depends on col1
    assert "check:check2" in impact_ids
    # Metric is not impacted
    assert "metric:min" not in impact_ids

    # check1 depends on dataset, not specifically col1 (in this graph model)
    assert "check:check1" not in impact_ids


def test_impact_file(sample_graph):
    analyzer = ImpactAnalyzer(sample_graph)
    impact = analyzer.get_impact_file("data.csv")

    impact_ids = {n.id for n in impact}

    # Everything depends on the file
    assert "dataset:ds1" in impact_ids
    assert "check:check1" in impact_ids
    assert "check:check2" in impact_ids
