"""The dbt export must see `column_thresholds`, not only `thresholds`.

HeldToSpec measures percentages where dbt asserts absolutes, so exporting
`column_uniqueness_percentage` as dbt's `unique` is stricter than the config
unless the config asked for exactly 100%. `DbtExporter` already warned about
that -- but it read `task.thresholds` only, and a per-column rule keeps its
bounds in `task.column_thresholds[column]`, which is the form
docs/CONFIG_REFERENCE.md documents.

So two configs with identical meaning produced opposite output:

    thresholds:                       column_thresholds:
      column_uniqueness_percentage:     dup:
        min: 100.0                        column_uniqueness_percentage:
                                            min: 100.0

    -> exported silently, correct     -> "configured None ... exported as
                                         'unique'", warning that the export
                                         is stricter when it is not

and a genuinely loose `min: 40.0` also read as "configured None", so the
warning was missing the one number that made it useful.
"""

from __future__ import annotations

import pytest
import yaml

from heldtospec.cli.dbt import DbtExporter
from heldtospec.config.models import RootConfig


def _config(threshold_block: str) -> RootConfig:
    return RootConfig.model_validate(
        yaml.safe_load(
            """
sources: [{name: s, files: [{alias: m, path: d.csv}]}]
validate:
  - name: t
    dataset: s
    scope: each_column
    column_metrics:
      - cols: [dup]
        metrics: [column_uniqueness_percentage]
"""
            + threshold_block
        )
    )


EXACT_AT_COLUMN_LEVEL = """
    column_thresholds:
      dup:
        column_uniqueness_percentage:
          min: 100.0
"""
EXACT_AT_TASK_LEVEL = """
    thresholds:
      column_uniqueness_percentage:
        min: 100.0
"""
LOOSE_AT_COLUMN_LEVEL = """
    column_thresholds:
      dup:
        column_uniqueness_percentage:
          min: 40.0
"""


def _export(block: str) -> DbtExporter:
    exporter = DbtExporter(_config(block))
    exporter.export()
    return exporter


def test_an_exact_column_threshold_raises_no_warning():
    """100% unique *is* dbt's `unique`. Warning about it is false alarm."""
    assert _export(EXACT_AT_COLUMN_LEVEL).approximated_metrics == []


def test_the_two_ways_of_saying_the_same_thing_agree():
    """The specific contradiction: identical semantics, opposite output."""
    at_column = _export(EXACT_AT_COLUMN_LEVEL).approximated_metrics
    at_task = _export(EXACT_AT_TASK_LEVEL).approximated_metrics
    assert at_column == at_task == []


def test_a_loose_column_threshold_still_warns():
    """The fix must not silence the warning it was built for."""
    approximated = _export(LOOSE_AT_COLUMN_LEVEL).approximated_metrics
    assert len(approximated) == 1, approximated
    assert approximated[0]["metric"] == "column_uniqueness_percentage"


def test_the_warning_names_the_configured_bound():
    """Without the number, the warning cannot explain the disagreement it
    exists to explain."""
    entry = _export(LOOSE_AT_COLUMN_LEVEL).approximated_metrics[0]
    assert entry["configured"] == "min: 40.0", entry


def test_no_threshold_at_all_is_reported_as_such():
    """Distinct from a threshold that simply is not the absolute one."""
    entry = _export("").approximated_metrics[0]
    assert entry["configured"] == "no threshold", entry


@pytest.mark.parametrize(
    ("block", "should_warn"),
    [(EXACT_AT_COLUMN_LEVEL, False), (LOOSE_AT_COLUMN_LEVEL, True), ("", True)],
)
def test_the_emitted_file_carries_the_warning_only_when_warranted(block, should_warn):
    """End to end: the comment block is what a reader of the file sees."""
    exporter = _export(block)
    header = exporter.approximation_comment()
    assert bool(header) is should_warn, header
