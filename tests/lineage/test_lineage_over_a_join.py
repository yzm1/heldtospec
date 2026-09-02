"""Lineage through a join, and the isolation that makes impact analysis useful.

`test_builder.py` builds graphs from single-file sources. A dataset assembled
from several files is where a lineage graph goes subtly wrong -- attributing a
check to the first file only, or to the alias rather than the path -- and it is
the case someone actually asks about, because "what feeds this check" has a
boring answer until a join is involved.

The second property here matters as much as the first. An impact analysis that
returns everything is as useless as one that returns nothing: the answer people
act on is which checks they may safely ignore. So this asserts both what a
column reaches and what it does not.
"""

from __future__ import annotations

import textwrap

import pytest

from heldtospec.cli.config_loader import load_configs_from_paths
from heldtospec.lineage.analyzer import ImpactAnalyzer
from heldtospec.lineage.builder import LineageBuilder
from heldtospec.lineage.models import NodeType


@pytest.fixture
def graph(tmp_path):
    (tmp_path / "orders.csv").write_text("id,amount,region\n1,10,eu\n2,20,us\n")
    (tmp_path / "customers.csv").write_text("id,name\n1,alice\n2,bob\n")
    config = tmp_path / "c.yaml"
    config.write_text(
        textwrap.dedent("""
        sources:
          - name: joined
            files:
              - {alias: o, path: orders.csv}
              - {alias: cu, path: customers.csv}
            join:
              - {left: o.id, right: cu.id, how: inner}
          - name: solo
            files: [{alias: s, path: orders.csv}]
        validate:
          - name: joined_check
            dataset: joined
            scope: each_column
            column_metrics: [{cols: [amount], metrics: [column_min]}]
          - name: solo_check
            dataset: solo
            scope: each_column
            column_metrics: [{cols: [region], metrics: [column_null_percentage]}]
        """)
    )
    return LineageBuilder(load_configs_from_paths([str(config)])).build()


def _names(nodes, kind):
    return {node.label for node in nodes if node.type == kind}


def test_a_joined_check_reaches_both_source_files(graph):
    """The case the existing builder tests do not cover: one check, two files.

    Attributing it to `orders.csv` alone would be the easy mistake, and would
    make an impact analysis of `customers.csv` claim nothing depends on it.
    """
    dependencies = ImpactAnalyzer(graph).get_dependencies("check:joined_check")

    assert _names(dependencies, NodeType.FILE) == {"orders.csv", "customers.csv"}


def test_it_reaches_the_dataset_metric_and_column_too(graph):
    dependencies = ImpactAnalyzer(graph).get_dependencies("check:joined_check")

    assert _names(dependencies, NodeType.DATASET) == {"joined"}
    assert _names(dependencies, NodeType.METRIC) == {"column_min"}
    assert any(node.type == NodeType.COLUMN for node in dependencies), dependencies


def test_a_column_reaches_only_the_checks_that_use_it(graph):
    """The half that makes impact analysis worth running.

    One that returns everything is as useless as one that returns nothing: the
    answer people act on is which checks they may safely ignore.
    """
    impacted = ImpactAnalyzer(graph).get_impact_column("joined", "amount")

    assert "check:joined_check" in {node.id for node in impacted}
    assert "check:solo_check" not in {node.id for node in impacted}


def test_a_dataset_reaches_its_own_checks_and_no_others(graph):
    impacted = ImpactAnalyzer(graph).get_impact_dataset("solo")
    reached = {node.id for node in impacted}

    assert "check:solo_check" in reached
    assert "check:joined_check" not in reached


def test_the_two_datasets_share_a_file_without_sharing_checks(graph):
    """`orders.csv` feeds both datasets, which is the arrangement most likely
    to leak one dataset's checks into the other's impact set."""
    analyzer = ImpactAnalyzer(graph)

    joined = {n.id for n in analyzer.get_impact_dataset("joined")}
    solo = {n.id for n in analyzer.get_impact_dataset("solo")}

    assert joined & solo == set(), sorted(joined & solo)
