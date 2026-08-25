"""`windowed` must declare the column iteration its evaluator performs.

`EVALUATION_HANDLERS` maps this scope to `_evaluate_iterative_column_metrics`
deliberately - `_resolve_evaluation_handler`'s docstring names `windowed` as
"the notable case" where slicing shape does not communicate evaluation
semantics. But the scope declared only `PROVIDES_FULL_DATASOURCE`, and once
plan-time validation started enforcing the declaration it rejected

    scope: windowed
    columns: {amount: [column_null_percentage]}

as "column-specific metrics with aggregate scope 'windowed', where they cannot
execute". They execute fine: relaxing the rule showed the pairing produce one
row per window for the requested column, which is exactly what it should.

This is the same defect `column_range` had - `TestDeclaredCapabilitiesMatchBehaviour`
records that its capability was commented out "based on test expectation" while
its behaviour never changed.
"""

import datetime as dt

import polars as pl
import pytest

from quivra.capabilities import ScopeCapability
from quivra.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.scopes.strategies.windowed import WindowedScope


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "w.parquet"
    pl.DataFrame(
        {
            "ts": [dt.datetime(2024, 1, 1, h) for h in (0, 2, 5)],
            "amount": [10.0, 20.0, 30.0],
        }
    ).write_parquet(path)
    return path


def _run(source, **task_kwargs):
    from quivra.cli import run_pipeline

    discover_and_load_all_metrics()
    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="d", files=[FileSource(alias="main", path=str(source))]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="t",
                dataset="d",
                scope="windowed",
                scope_options={"timestamp_col": "ts", "window_size": "2h"},
                **task_kwargs,
            )
        ],
    )
    frame, _, _ = run_pipeline(config)
    return frame


def test_the_declared_capability_matches_the_evaluator_it_is_mapped_to():
    """Pins the cause, not the symptom: a future edit to either side that
    breaks the correspondence fails here rather than in a user's config."""
    from quivra.evaluator import EVALUATION_HANDLERS, _evaluate_iterative_column_metrics

    assert EVALUATION_HANDLERS["windowed"] is _evaluate_iterative_column_metrics
    assert ScopeCapability.ITERATES_OVER_COLUMNS in WindowedScope.provides_capabilities


def test_column_metrics_are_accepted_and_produce_one_row_per_window(source):
    frame = _run(source, columns={"amount": ["column_null_percentage"]})
    assert frame.height == 3, frame
    assert set(frame["column"].to_list()) == {"amount"}
    assert frame["window_start"].n_unique() == 3


def test_aggregate_metrics_still_work(source):
    """The guard: declaring column iteration must not break the other form."""
    frame = _run(source, checks=["row_count"])
    assert frame["window_start"].n_unique() == 3
    assert not frame.is_empty()


def test_the_window_metadata_survives_either_form(source):
    for kwargs in ({"columns": {"amount": ["column_null_percentage"]}},
                   {"checks": ["row_count"]}):
        frame = _run(source, **kwargs)
        assert "window_start" in frame.columns
        assert "window_end" in frame.columns
