from heldtospec.config.models import (
    AnalysisTask,
    DataSourceDefinition,
    FileSource,
    RootConfig,
)
from heldtospec.lineage.builder import LineageBuilder
from heldtospec.lineage.models import EdgeType, NodeType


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


class TestADatabaseSourceIsInTheGraph:
    """`hasattr(file_source, "path")` was the whole test for "is this a file".

    `DataSourceDefinition.files` is `list[FileSource | DatabaseSource]` and a
    DatabaseSource has `connection_uri`, not `path` - so a database-backed
    dataset got no source node and no edge at all, and `lineage show` drew it
    hanging in mid-air::

        subgraph Datasets
            dataset_warehouse[("warehouse")]
        end
        check_t1 -.-> dataset_warehouse        <- nothing feeds it

    The comment above the guard said "assuming FileSource for now".
    """

    def _graph(self, uri="postgres://user:sup3rs3cret@db.internal:5432/prod"):
        from heldtospec.config.models import (
            AnalysisTask,
            DatabaseSource,
            DataSourceDefinition,
            RootConfig,
        )
        from heldtospec.lineage.builder import LineageBuilder

        config = RootConfig(
            data_sources=[
                DataSourceDefinition(
                    name="warehouse",
                    files=[
                        DatabaseSource(
                            alias="main",
                            connection_uri=uri,
                            query="SELECT * FROM orders",
                        )
                    ],
                )
            ],
            analysis_tasks=[
                AnalysisTask(
                    name="t1", dataset="warehouse", scope="table", checks=["row_count"]
                )
            ],
        )
        return LineageBuilder(config).build()

    def test_the_database_gets_a_node(self):
        from heldtospec.lineage.models import NodeType

        graph = self._graph()
        databases = [n for n in graph.nodes.values() if n.type == NodeType.DATABASE]
        assert len(databases) == 1
        assert databases[0].metadata["alias"] == "main"
        assert databases[0].metadata["query"] == "SELECT * FROM orders"

    def test_the_dataset_loads_from_it(self):
        from heldtospec.lineage.models import EdgeType, NodeType

        graph = self._graph()
        database = next(n for n in graph.nodes.values() if n.type == NodeType.DATABASE)
        assert [
            e
            for e in graph.edges
            if e.source == "dataset:warehouse"
            and e.target == database.id
            and e.type == EdgeType.LOADS_FROM
        ]

    def test_the_password_is_masked_in_the_id_and_the_label(self):
        """Lineage output is meant to be pasted into a PR or a wiki."""
        graph = self._graph()
        assert "sup3rs3cret" not in repr(graph.model_dump())
        node = next(n for n in graph.nodes.values() if n.id.startswith("database:"))
        assert node.label == "postgres://user:****@db.internal:5432/prod"

    def test_the_password_is_masked_in_both_rendered_formats(self):
        from heldtospec.lineage.renderers.dot import DotRenderer
        from heldtospec.lineage.renderers.mermaid import MermaidRenderer

        graph = self._graph()
        for renderer in (DotRenderer(graph), MermaidRenderer(graph)):
            output = renderer.render()
            assert "sup3rs3cret" not in output
            assert "****" in output

    def test_a_uri_without_a_password_is_left_alone(self):
        graph = self._graph(uri="sqlite:///local.db")
        node = next(n for n in graph.nodes.values() if n.id.startswith("database:"))
        assert node.label == "sqlite:///local.db"

    def test_a_file_source_is_unchanged(self):
        from heldtospec.config.models import (
            DataSourceDefinition,
            FileSource,
            RootConfig,
        )
        from heldtospec.lineage.builder import LineageBuilder
        from heldtospec.lineage.models import NodeType

        graph = LineageBuilder(
            RootConfig(
                data_sources=[
                    DataSourceDefinition(
                        name="ds", files=[FileSource(alias="f", path="data.csv")]
                    )
                ],
                analysis_tasks=[],
            )
        ).build()
        assert graph.nodes["file:data.csv"].type == NodeType.FILE


class TestTheColumnsShorthandIsNotWalkedTwice:
    """`AnalysisTask` folds `columns:` into `column_metrics` itself, and the
    builder then walked both - so every shorthand declaration was visited
    twice::

        columns: {a: [null_count], b: [null_count]}
        -> x2 check:t1 -depends_on-> column:sales.a
        -> x2 check:t1 -depends_on-> column:sales.b
        -> x4 check:t1 -uses->      metric:null_count
           12 edges where 6 are the truth, all 12 drawn.
    """

    def _graph(self):
        from heldtospec.config.models import (
            AnalysisTask,
            DataSourceDefinition,
            FileSource,
            RootConfig,
        )
        from heldtospec.lineage.builder import LineageBuilder

        return LineageBuilder(
            RootConfig(
                data_sources=[
                    DataSourceDefinition(
                        name="sales", files=[FileSource(alias="f", path="s.csv")]
                    )
                ],
                analysis_tasks=[
                    AnalysisTask(
                        name="t1",
                        dataset="sales",
                        scope="each_column",
                        columns={"a": ["null_count"], "b": ["null_count"]},
                    )
                ],
            )
        ).build()

    def test_no_edge_appears_twice(self):
        from collections import Counter

        graph = self._graph()
        counts = Counter((e.source, e.target, e.type.value) for e in graph.edges)
        assert not [k for k, n in counts.items() if n > 1], counts

    def test_the_edges_are_exactly_the_six_relationships(self):
        graph = self._graph()
        assert {(e.source, e.target) for e in graph.edges} == {
            ("dataset:sales", "file:s.csv"),
            ("check:t1", "dataset:sales"),
            ("check:t1", "column:sales.a"),
            ("check:t1", "column:sales.b"),
            ("column:sales.a", "dataset:sales"),
            ("column:sales.b", "dataset:sales"),
            ("check:t1", "metric:null_count"),
        }
        assert len(graph.edges) == 7

    def test_the_shorthand_columns_are_still_present(self):
        """The point is not to lose them - only to visit them once."""
        graph = self._graph()
        assert "column:sales.a" in graph.nodes
        assert "column:sales.b" in graph.nodes


class TestAddEdgeIgnoresARepeat:
    def _edge(self, source="a", target="b"):
        from heldtospec.lineage.models import Edge, EdgeType

        return Edge(source=source, target=target, type=EdgeType.USES)

    def test_the_same_edge_twice_is_stored_once(self):
        from heldtospec.lineage.models import LineageGraph

        graph = LineageGraph()
        graph.add_edge(self._edge())
        graph.add_edge(self._edge())
        assert len(graph.edges) == 1

    def test_a_different_type_is_a_different_edge(self):
        from heldtospec.lineage.models import Edge, EdgeType, LineageGraph

        graph = LineageGraph()
        graph.add_edge(self._edge())
        graph.add_edge(Edge(source="a", target="b", type=EdgeType.DEPENDS_ON))
        assert len(graph.edges) == 2

    def test_edges_supplied_at_construction_are_indexed(self):
        """A graph built with `edges=[...]` never went through add_edge."""
        from heldtospec.lineage.models import LineageGraph

        graph = LineageGraph(edges=[self._edge()])
        graph.add_edge(self._edge())
        assert len(graph.edges) == 1

    def test_ten_thousand_edges_do_not_take_a_linear_scan_each(self):
        """The obvious `any(...)` implementation took 4.5s here."""
        import time

        from heldtospec.lineage.models import LineageGraph

        graph = LineageGraph()
        started = time.perf_counter()
        for index in range(10_000):
            graph.add_edge(self._edge(source=f"s{index}", target=f"t{index}"))
        elapsed = time.perf_counter() - started
        assert len(graph.edges) == 10_000
        assert elapsed < 2.0, f"took {elapsed:.1f}s"


class TestNoSourceUriCarriesItsPasswordIntoTheGraph:
    """Lineage output is meant to be pasted into a PR, a wiki or a ticket.

    Three places held the credential verbatim: the FILE node's label (`path`
    is documented as "File path or URL (s3://, http://)"), the DATABASE node's
    label, and `metadata["definition"]`, which was the whole
    `DataSourceDefinition` dumped raw::

        n0[["https://user:sup3rs3cret@host/data.csv"]]

    Masking uses `_mask_credentials`, the same helper `errors.py` and the
    ingest layer use, so the three agree on what a masked URI looks like.
    """

    def _graph(self, **kwargs):
        from heldtospec.config.models import DataSourceDefinition, RootConfig
        from heldtospec.lineage.builder import LineageBuilder

        return LineageBuilder(
            RootConfig(
                data_sources=[DataSourceDefinition(name="ds", **kwargs)],
                analysis_tasks=[],
            )
        ).build()

    def _file_graph(self, path):
        from heldtospec.config.models import FileSource

        return self._graph(files=[FileSource(alias="f", path=path)])

    def _database_graph(self, uri):
        from heldtospec.config.models import DatabaseSource

        return self._graph(
            files=[DatabaseSource(alias="f", connection_uri=uri, query="SELECT 1")]
        )

    def test_a_credentialed_url_is_masked_in_the_file_label(self):
        graph = self._file_graph("https://user:sup3rs3cret@host/data.csv")
        labels = [n.label for n in graph.nodes.values() if n.id.startswith("file:")]
        assert labels == ["https://user:****@host/data.csv"]

    def test_an_ordinary_path_is_untouched(self):
        graph = self._file_graph("data/sales.csv")
        assert "file:data/sales.csv" in graph.nodes
        assert graph.nodes["file:data/sales.csv"].label == "data/sales.csv"

    def test_the_dataset_definition_metadata_is_masked_too(self):
        """Nothing reads it back today, but it ships with the graph."""
        graph = self._file_graph("https://user:sup3rs3cret@host/data.csv")
        assert "sup3rs3cret" not in repr(graph.nodes["dataset:ds"].metadata)
        assert "****" in repr(graph.nodes["dataset:ds"].metadata)

    def test_a_database_definition_is_masked_in_the_metadata(self):
        graph = self._database_graph("postgres://u:sup3rs3cret@h:5432/db")
        assert "sup3rs3cret" not in repr(graph.nodes["dataset:ds"].metadata)

    def test_nothing_leaks_through_a_full_model_dump(self):
        for graph in (
            self._file_graph("https://user:sup3rs3cret@host/data.csv"),
            self._database_graph("postgres://u:sup3rs3cret@h:5432/db"),
        ):
            assert "sup3rs3cret" not in repr(graph.model_dump())

    def test_nothing_leaks_through_either_renderer(self):
        from heldtospec.lineage.renderers.dot import DotRenderer
        from heldtospec.lineage.renderers.mermaid import MermaidRenderer

        for graph in (
            self._file_graph("https://user:sup3rs3cret@host/data.csv"),
            self._database_graph("postgres://u:sup3rs3cret@h:5432/db"),
        ):
            for renderer in (DotRenderer(graph), MermaidRenderer(graph)):
                output = renderer.render()
                assert "sup3rs3cret" not in output, output
                assert "****" in output

    def test_the_node_id_is_masked_as_well(self):
        """`_safe_id` derives the rendered id from `node.id`, so an unmasked
        id puts the password in the diagram in mangled form."""
        graph = self._file_graph("https://user:sup3rs3cret@host/data.csv")
        assert not [nid for nid in graph.nodes if "sup3rs3cret" in nid]
