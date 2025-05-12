# tests/unit/test_view_strategies.py
import polars as pl
import pytest
from polars.testing import assert_frame_equal
from pydantic import (
    ValidationError as PydanticValidationError,  # Import for specific test
)

from quivra.capabilities import ViewCapability
from quivra.config import (  # Added ColumnMetricRule import
    AnalysisTask,
    ColumnMetricRule,
)
from quivra.errors import ConfigError, ViewError
from quivra.view_strategies import (
    ALL_VIEW_STRATEGIES,
    ColumnGlobalStrategy,
    GroupedColumnIterativeOptions,
    GroupedColumnIterativeStrategy,
    PredictorTargetCorrelationOptions,
    PredictorTargetCorrelationStrategy,
    SliceAggregateOptions,
    SliceAggregateStrategy,
    SliceColumnIterativeOptions,
    SliceColumnIterativeStrategy,
    get_view_strategy_instance,
)


# --- Test Data ---
@pytest.fixture
def sample_lazyframe_for_strategies() -> pl.LazyFrame:  # Renamed for clarity
    return pl.LazyFrame(
        {
            "id": [1, 1, 2, 2, 3],
            "order_val": [10, 20, 10, 30, 10],
            "col_a": [100, 101, 200, 201, 300],
            "col_b": ["x", "y", "x", "z", "y"],
            "col_c": [1.1, 1.2, 2.1, 2.2, 3.1],
        }
    )


@pytest.fixture
def available_cols_for_strategies(
    sample_lazyframe_for_strategies: pl.LazyFrame,
) -> list[str]:  # Renamed
    return sample_lazyframe_for_strategies.collect_schema().names()


# --- Helper ---
def create_task_for_strategy(
    strategy_name: str, options: dict, data_source: str = "ds_strat_test"
) -> AnalysisTask:  # Renamed
    return AnalysisTask(
        name=f"task_strat_{strategy_name}",
        dataset=data_source,
        view=strategy_name,
        strategy_options=options,
    )


# --- ColumnGlobalStrategy Tests ---
def test_column_global_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = ColumnGlobalStrategy()
    task = create_task_for_strategy("column_global", {})
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, strategy.options_model)
    assert strategy.provides_capabilities == {
        ViewCapability.PROVIDES_FULL_DATASOURCE,
        ViewCapability.ITERATES_OVER_COLUMNS,
    }
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 1
    assert_frame_equal(
        slices[0][0].collect(), sample_lazyframe_for_strategies.collect()
    )


# --- GroupedColumnIterativeStrategy Tests ---
def test_grouped_column_iterative_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = GroupedColumnIterativeStrategy()
    options = {"id_col": "id", "order_col": "order_val"}
    task = create_task_for_strategy("grouped_column_iterative", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, GroupedColumnIterativeOptions)
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 3
    assert slices[0][1]["id"] == 1  # Check meta info for group id


def test_grouped_column_iterative_missing_cols(
    available_cols_for_strategies: list[str],
):  # Removed sample_lazyframe (ARG001)
    strategy = GroupedColumnIterativeStrategy()
    task_bad_id = create_task_for_strategy(
        "grouped_column_iterative", {"id_col": "bad_id", "order_col": "order_val"}
    )
    with pytest.raises(ConfigError, match="id_col 'bad_id' not found"):
        strategy.get_validated_options(task_bad_id, available_cols_for_strategies)


# --- SliceColumnIterativeStrategy Tests ---
def test_slice_column_iterative_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SliceColumnIterativeStrategy()
    options = {"column_range": "order_val,col_b"}
    task = create_task_for_strategy("slice_column_iterative", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 1
    assert slices[0][1]["column_range_applied"] == "order_val,col_b"
    assert slices[0][0].columns == ["order_val", "col_a", "col_b"]


def test_slice_column_iterative_invalid_range(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SliceColumnIterativeStrategy()
    task_bad_range = create_task_for_strategy(
        "slice_column_iterative", {"column_range": "col_a,non_existent"}
    )
    validated_options = strategy.get_validated_options(
        task_bad_range, available_cols_for_strategies
    )
    with pytest.raises(ConfigError, match="End column 'non_existent' not in columns"):
        list(
            strategy.generate_slices(
                sample_lazyframe_for_strategies, task_bad_range, validated_options
            )
        )


# --- SliceAggregateStrategy Tests ---
def test_slice_aggregate_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SliceAggregateStrategy()
    options = {"column_range": "col_a,col_c"}
    task = create_task_for_strategy("slice_aggregate", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    # Test for PydanticValidationError when column_metrics is used with slice_aggregate
    # This validation is now in AnalysisTask model itself or should be enforced by the CLI before strategy instantiation.
    # The strategy's validate_options_against_schema doesn't see task_config.column_metrics directly.
    # However, the CLI's _validate_metric_capabilities would catch if a column_metric is incompatible.
    # For this unit test, we can check if the AnalysisTask model itself rejects it.
    # (This was already in your test_view_strategies_py_v1 for SliceAggregateStrategy)
    with pytest.raises(PydanticValidationError):
        AnalysisTask(
            name="task_slice_agg_bad_metrics",
            data_source_name="ds1",
            data_view_strategy="slice_aggregate",
            strategy_options=options,
            column_metrics=[
                ColumnMetricRule(cols=["col_a"], metrics=["m1"])
            ],  # This should fail
        )
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 1
    assert slices[0][0].columns == ["col_a", "col_b", "col_c"]


# --- PredictorTargetCorrelationStrategy Tests ---
def test_predictor_target_correlation_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = PredictorTargetCorrelationStrategy()
    options = {
        "predictor_cols": ["col_a", "col_c"],
        "target_cols": ["order_val"],
        "group_by_cols": ["id"],
    }
    task = create_task_for_strategy("predictor_target_correlation", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 3
    _X_lazy, y_series_slice0 = slices[0][0]
    assert isinstance(y_series_slice0, pl.Series)  # Check type
    # Corrected: Polars Series comparison is .equals()
    expected_y_g1 = (
        sample_lazyframe_for_strategies.filter(pl.col("id") == 1)
        .select("order_val")
        .collect()
        .to_series()
    )
    assert y_series_slice0.equals(expected_y_g1)


def test_predictor_target_missing_cols(
    available_cols_for_strategies: list[str],
):  # Removed sample_lazyframe
    strategy = PredictorTargetCorrelationStrategy()
    task_bad_preds = create_task_for_strategy(
        "predictor_target_correlation",
        {"predictor_cols": ["non_existent"], "target_cols": ["col_a"]},
    )
    with pytest.raises(
        ConfigError,
        match="Missing columns specified in strategy_options: \\['non_existent'\\]",
    ):
        strategy.get_validated_options(task_bad_preds, available_cols_for_strategies)


# --- General Strategy Tests ---
def test_get_view_strategy_instance_invalid():  # Removed sample_lazyframe
    with pytest.raises(
        ConfigError, match="Unknown view strategy name: 'invalid_strategy_name'"
    ):
        get_view_strategy_instance("invalid_strategy_name")


def test_all_strategies_have_unique_names_and_are_testable():  # Removed sample_lazyframe
    names = [s.strategy_name for s in ALL_VIEW_STRATEGIES.values()]
    assert len(names) == len(set(names)), "Strategy names are not unique"
    for name in names:
        instance = get_view_strategy_instance(name)
        assert isinstance(instance, tuple(ALL_VIEW_STRATEGIES.values()))
