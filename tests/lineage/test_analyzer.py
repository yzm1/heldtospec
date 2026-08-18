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


def test_get_dependencies(sample_graph):
    analyzer = ImpactAnalyzer(sample_graph)
    deps = analyzer.get_dependencies("check:check2")

    dep_ids = {n.id for n in deps}

    # check2 depends on col1 and uses min metric
    assert "column:ds1.col1" in dep_ids
    assert "metric:min" in dep_ids

    # col1 depends on ds1
    assert "dataset:ds1" in dep_ids

    # ds1 loads from f1
    assert "file:data.csv" in dep_ids


def test_validate_unused(sample_graph):
    # sample_graph has col2 unused
    analyzer = ImpactAnalyzer(sample_graph)
    issues = analyzer.validate()
    assert len(issues) == 1
    assert issues[0].type == "unused_column"
    assert issues[0].node_id == "column:ds1.col2"


def test_validate_unused_dataset():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="unused_ds", files=[FileSource(alias="f1", path="data.csv")]
            )
        ],
        analysis_tasks=[],
    )
    builder = LineageBuilder(config)
    graph = builder.build()
    analyzer = ImpactAnalyzer(graph)

    issues = analyzer.validate()
    assert len(issues) == 1
    assert issues[0].type == "unused_dataset"
    assert issues[0].node_id == "dataset:unused_ds"


def test_validate_unused_column():
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1",
                files=[FileSource(alias="f1", path="data.csv", cols=["unused_col"])],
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
    analyzer = ImpactAnalyzer(graph)

    issues = analyzer.validate()
    # unused_col is defined but not checked
    assert any(
        i.type == "unused_column" and i.node_id == "column:ds1.unused_col"
        for i in issues
    )


def test_impact_file(sample_graph):
    analyzer = ImpactAnalyzer(sample_graph)
    impact = analyzer.get_impact_file("data.csv")

    impact_ids = {n.id for n in impact}

    # Everything depends on the file
    assert "dataset:ds1" in impact_ids
    assert "check:check1" in impact_ids
    assert "check:check2" in impact_ids


class TestValidateCatchesReferencesTheRunWillReject:
    """`lineage validate` answered "No issues found" for configs the run refused.

    Two referential errors got through. The builder drops the check-to-dataset
    edge when the dataset is not defined, so the check node just floats free
    and nothing downstream notices; and the graph gains a metric node for any
    string at all, so a typo rendered as a perfectly ordinary metric::

        $ quivra lineage validate -c dangling.yaml
        Lineage validation passed. No issues found.          exit 0
        $ quivra -c dangling.yaml
        ERROR Task 't2' references unknown data source 'NO_SUCH_DATASET'.
              Defined data sources: ['sales'].                exit 2

    Meanwhile `validate` did check for cycles, which this graph cannot contain:
    every edge runs check -> {dataset -> file, column -> dataset, metric}, and
    check nodes never have incoming edges. It was checking the one thing that
    cannot go wrong and missing the two that do.
    """

    def _graph(self, tasks, sources=("ds1",)):
        config = RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name=name, files=[FileSource(alias="f1", path="data.csv")]
                )
                for name in sources
            ],
            analysis_tasks=tasks,
        )
        return LineageBuilder(config).build()

    def test_a_dataset_that_is_not_defined_is_an_error(self):
        graph = self._graph(
            [
                AnalysisTask(
                    name="t2",
                    dataset="NO_SUCH_DATASET",
                    scope="table",
                    checks=["row_count"],
                )
            ]
        )
        issues = ImpactAnalyzer(graph).validate()
        missing = [i for i in issues if i.type == "missing_dataset"]
        assert len(missing) == 1
        assert missing[0].severity == "error"
        assert missing[0].node_id == "check:t2"
        assert "NO_SUCH_DATASET" in missing[0].message
        assert "['ds1']" in missing[0].message

    def test_a_dataset_that_is_defined_is_not_reported(self):
        graph = self._graph(
            [
                AnalysisTask(
                    name="t1", dataset="ds1", scope="table", checks=["row_count"]
                )
            ]
        )
        issues = ImpactAnalyzer(graph).validate()
        assert not [i for i in issues if i.type == "missing_dataset"]

    def test_an_unregistered_metric_is_an_error_when_the_names_are_supplied(self):
        graph = self._graph(
            [
                AnalysisTask(
                    name="t1",
                    dataset="ds1",
                    scope="table",
                    checks=["row_count", "no_such_metric_at_all"],
                )
            ]
        )
        issues = ImpactAnalyzer(graph).validate(known_metrics={"row_count"})
        unknown = [i for i in issues if i.type == "unknown_metric"]
        assert len(unknown) == 1
        assert unknown[0].node_id == "metric:no_such_metric_at_all"
        assert "['t1']" in unknown[0].message, unknown[0].message

    def test_metric_names_are_not_guessed_at_when_they_are_not_supplied(self):
        """The analyzer has no business inventing a registry - a config's own
        `metric_packages` can extend it, and the CLI is what knows that."""
        graph = self._graph(
            [
                AnalysisTask(
                    name="t1",
                    dataset="ds1",
                    scope="table",
                    checks=["no_such_metric_at_all"],
                )
            ]
        )
        assert not [
            i for i in ImpactAnalyzer(graph).validate() if i.type == "unknown_metric"
        ]

    def test_a_real_metric_is_not_reported(self):
        from quivra.metric_loader import discover_and_load_all_metrics
        from quivra.registry import get_all_metrics

        discover_and_load_all_metrics()
        graph = self._graph(
            [
                AnalysisTask(
                    name="t1", dataset="ds1", scope="table", checks=["row_count"]
                )
            ]
        )
        issues = ImpactAnalyzer(graph).validate(known_metrics=set(get_all_metrics()))
        assert not [i for i in issues if i.type == "unknown_metric"]

    def test_the_builder_records_the_dataset_a_check_asked_for(self):
        """Recorded even when it does not resolve - that is the case that
        needs seeing, and it is the only place the name survives."""
        graph = self._graph(
            [
                AnalysisTask(
                    name="t2", dataset="gone", scope="table", checks=["row_count"]
                )
            ]
        )
        assert graph.nodes["check:t2"].metadata["dataset"] == "gone"
        assert not [
            e for e in graph.edges if e.source == "check:t2" and "dataset:" in e.target
        ]
