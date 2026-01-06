import pytest
from pydantic import ValidationError

from quivra.config import AnalysisTask
from quivra.errors import ConfigError
from quivra.scopes.strategies import (
    ColumnGlobalScope,
    GroupedColumnIterativeScope,
    PredictorTargetCorrelationScope,
    SliceAggregateScope,
    SliceColumnIterativeScope,
    get_scope,
)


def test_scope_alias_each_column():
    # Test that 'scope' alias works and accepts 'each_column'
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "each_column"}
    )
    assert task.scope == "each_column"

    # Verify strategy resolution
    strategy = get_scope(task.scope)
    assert isinstance(strategy, ColumnGlobalScope)


def test_scope_alias_table():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "table"}
    )
    assert task.scope == "table"

    strategy = get_scope(task.scope)
    assert isinstance(strategy, SliceAggregateScope)


def test_scope_alias_per_group():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "per_group"}
    )
    assert task.scope == "per_group"

    strategy = get_scope(task.scope)
    assert isinstance(strategy, GroupedColumnIterativeScope)


def test_scope_alias_column_range():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "column_range"}
    )
    assert task.scope == "column_range"

    strategy = get_scope(task.scope)
    assert isinstance(strategy, SliceColumnIterativeScope)


def test_scope_alias_correlation():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "correlation"}
    )
    assert task.scope == "correlation"

    strategy = get_scope(task.scope)
    assert isinstance(strategy, PredictorTargetCorrelationScope)


def test_view_alias_still_works():
    # Test that 'view' alias still works
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "view": "columns"}
    )
    assert task.scope == "columns"

    # Verify strategy resolution (should succeed as alias is restored)
    strategy = get_scope(task.scope)
    assert strategy.scope_name == "each_column"


def test_mixed_scope_and_view():
    # Pydantic V2 AliasChoices: checks in order. If 'scope' is present, it uses it.
    task = AnalysisTask.model_validate(
        {
            "name": "test_task",
            "dataset": "ds1",
            "scope": "each_column",
            "view": "columns",
        }
    )
    assert task.scope == "each_column"
