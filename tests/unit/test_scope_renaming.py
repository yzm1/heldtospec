import pytest
from pydantic import ValidationError

from quivra.config import AnalysisTask
from quivra.errors import ConfigError
from quivra.views.strategies import (
    ColumnGlobalStrategy,
    GroupedColumnIterativeStrategy,
    PredictorTargetCorrelationStrategy,
    SliceAggregateStrategy,
    SliceColumnIterativeStrategy,
    get_view_strategy_instance,
)


def test_scope_alias_each_column():
    # Test that 'scope' alias works and accepts 'each_column'
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "each_column"}
    )
    assert task.data_view_strategy == "each_column"

    # Verify strategy resolution
    strategy = get_view_strategy_instance(task.data_view_strategy)
    assert isinstance(strategy, ColumnGlobalStrategy)


def test_scope_alias_table():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "table"}
    )
    assert task.data_view_strategy == "table"

    strategy = get_view_strategy_instance(task.data_view_strategy)
    assert isinstance(strategy, SliceAggregateStrategy)


def test_scope_alias_per_group():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "per_group"}
    )
    assert task.data_view_strategy == "per_group"

    strategy = get_view_strategy_instance(task.data_view_strategy)
    assert isinstance(strategy, GroupedColumnIterativeStrategy)


def test_scope_alias_column_range():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "column_range"}
    )
    assert task.data_view_strategy == "column_range"

    strategy = get_view_strategy_instance(task.data_view_strategy)
    assert isinstance(strategy, SliceColumnIterativeStrategy)


def test_scope_alias_correlation():
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "scope": "correlation"}
    )
    assert task.data_view_strategy == "correlation"

    strategy = get_view_strategy_instance(task.data_view_strategy)
    assert isinstance(strategy, PredictorTargetCorrelationStrategy)


def test_view_alias_still_works():
    # Test that 'view' alias still works
    task = AnalysisTask.model_validate(
        {"name": "test_task", "dataset": "ds1", "view": "columns"}
    )
    assert task.data_view_strategy == "columns"

    # Verify strategy resolution (should succeed as alias is restored)
    from quivra.views.strategies import get_view_strategy_instance

    strategy = get_view_strategy_instance(task.data_view_strategy)
    assert strategy.strategy_name == "each_column"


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
    assert task.data_view_strategy == "each_column"
