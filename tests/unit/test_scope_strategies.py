# tests/unit/test_scope_strategies.py
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from heldtospec.capabilities import ScopeCapability
from heldtospec.config import AnalysisTask
from heldtospec.errors import ConfigError
from heldtospec.scopes.helpers import impact, vertical_iter
from heldtospec.scopes.strategies import (
    ALL_SCOPES,
    ColumnGlobalScope,
    ColumnGlobalScopeOptions,
    EachRowScope,
    EachRowScopeOptions,
    GroupedColumnIterativeScope,
    GroupedColumnIterativeScopeOptions,
    PartitionedScope,
    PartitionedScopeOptions,
    PredictorTargetCorrelationScope,
    PredictorTargetCorrelationScopeOptions,
    SampledScope,
    SampledScopeOptions,
    SliceAggregateScope,
    SliceAggregateScopeOptions,
    SliceColumnIterativeScope,
    SliceColumnIterativeScopeOptions,
    get_scope,
)


# --- Test Data ---
@pytest.fixture
def sample_lazyframe_for_strategies() -> pl.LazyFrame:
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
) -> list[str]:
    return sample_lazyframe_for_strategies.collect_schema().names()


# --- Helper ---
def create_task_for_strategy(
    strategy_name_arg: str, options: dict, data_source_arg: str = "ds_strat_test"
) -> AnalysisTask:
    return AnalysisTask(
        name=f"task_strat_{strategy_name_arg}",
        data_source_name=data_source_arg,
        scope=strategy_name_arg,
        scope_options=options,
        default_metrics=[],
        column_metrics=[],
    )


# --- ColumnGlobalScope Tests ---
def test_column_global_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = ColumnGlobalScope()
    task = create_task_for_strategy("each_column", {})
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, ColumnGlobalScopeOptions)
    assert strategy.provides_capabilities == {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
        ScopeCapability.ITERATES_OVER_COLUMNS,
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


# --- EachRowStrategy Tests ---
def test_each_row_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = EachRowScope()
    task = create_task_for_strategy("each_row", {})
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, EachRowScopeOptions)
    assert strategy.provides_capabilities == {
        ScopeCapability.PROVIDES_FULL_DATASOURCE,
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
    strategy = GroupedColumnIterativeScope()
    options = {"group_by": "id", "order_by": "order_val"}
    task = create_task_for_strategy("per_group", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, GroupedColumnIterativeScopeOptions)
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 3
    assert slices[0][1]["id"] == 1
    assert slices[1][1]["id"] == 2
    assert slices[2][1]["id"] == 3
    group2_df = slices[1][0].collect()
    assert group2_df["order_val"].to_list() == [10, 30]


def test_grouped_column_iterative_missing_cols(
    available_cols_for_strategies: list[str],
):
    strategy = GroupedColumnIterativeScope()
    task_bad_id = create_task_for_strategy(
        "per_group", {"group_by": "bad_id", "order_by": "order_val"}
    )
    expected_error_pattern = r"Task 'task_strat_per_group', per_group: group_by 'bad_id' not in \['id', 'order_val', 'col_a', 'col_b', 'col_c'\]"
    with pytest.raises(ConfigError, match=expected_error_pattern):
        strategy.get_validated_options(task_bad_id, available_cols_for_strategies)

    task_bad_order = create_task_for_strategy(
        "per_group", {"group_by": "id", "order_by": "bad_order"}
    )
    expected_error_pattern_order = r"Task 'task_strat_per_group', per_group: order_by 'bad_order' not in \['id', 'order_val', 'col_a', 'col_b', 'col_c'\]"
    with pytest.raises(ConfigError, match=expected_error_pattern_order):
        strategy.get_validated_options(task_bad_order, available_cols_for_strategies)


# --- SliceColumnIterativeStrategy Tests ---
def test_slice_column_iterative_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SliceColumnIterativeScope()
    options = {"column_range": "order_val,col_b"}
    task = create_task_for_strategy("column_range", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, SliceColumnIterativeScopeOptions)
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    # Range order_val..col_b includes: order_val, col_a, col_b -> 3 columns
    assert len(slices) == 3
    assert slices[0][1]["column_range_applied"] == "order_val,col_b"

    cols = {s[1]["column"] for s in slices}
    assert cols == {"order_val", "col_a", "col_b"}


def test_slice_column_iterative_invalid_range(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SliceColumnIterativeScope()
    task_bad_range = create_task_for_strategy(
        "column_range", {"column_range": "col_a,non_existent"}
    )

    # The error is raised by option validation now, not by slice generation.
    # It used to surface only once slices were produced, which meant `--plan`
    # accepted the config and the run reported it as a *metric* failure (exit
    # 4) -- blaming the data for a mistake in the config. Validating here
    # makes it a configuration error, caught before anything executes.
    with pytest.raises(ConfigError, match=r"column_range names \['non_existent'\]"):
        strategy.get_validated_options(task_bad_range, available_cols_for_strategies)

    # The check inside `generate_slices` stays as a backstop for any caller
    # that builds options directly instead of going through validation.
    options = SliceColumnIterativeScopeOptions(column_range="col_a,non_existent")
    with pytest.raises(ConfigError, match=r"Columns not found: \['non_existent'\]"):
        list(
            strategy.generate_slices(
                sample_lazyframe_for_strategies, task_bad_range, options
            )
        )


# --- SliceAggregateStrategy Tests ---
def test_slice_aggregate_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SliceAggregateScope()
    options = {"column_range": "col_a,col_c"}
    task = create_task_for_strategy("table", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, SliceAggregateScopeOptions)

    metric_requires_iteration = {ScopeCapability.ITERATES_OVER_COLUMNS}
    strategy_provides_aggregate = strategy.provides_capabilities

    if not metric_requires_iteration.issubset(strategy_provides_aggregate):
        pass
    else:
        pytest.fail("Simulated capability check incorrectly passed.")

    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 1
    # FIX: Use .collect_schema().names() for LazyFrame
    assert slices[0][0].collect_schema().names() == ["col_a", "col_b", "col_c"]
    assert slices[0][1]["column_range_applied"] == "col_a,col_c"


# --- PredictorTargetCorrelationStrategy Tests ---
def test_predictor_target_correlation_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = PredictorTargetCorrelationScope()
    options = {
        "predictor_cols": ["col_a", "col_c"],
        "target_cols": ["order_val"],
        "group_by_cols": ["id"],
    }
    task = create_task_for_strategy("correlation", options)
    validated_options = strategy.get_validated_options(
        task, available_cols_for_strategies
    )
    assert isinstance(validated_options, PredictorTargetCorrelationScopeOptions)
    slices = list(
        strategy.generate_slices(
            sample_lazyframe_for_strategies, task, validated_options
        )
    )
    assert len(slices) == 3

    slice0_data, slice0_meta = slices[0]
    _X_lazy, y_series_slice0 = slice0_data
    assert slice0_meta["id"] == 1
    assert slice0_meta["target_column"] == "order_val"
    assert isinstance(y_series_slice0, pl.Series)
    expected_y_g1 = (
        sample_lazyframe_for_strategies.filter(pl.col("id") == 1)
        .select("order_val")
        .sort("order_val")
        .collect()
        .to_series()
    )
    assert sorted(y_series_slice0.to_list()) == sorted(expected_y_g1.to_list())
    # FIX: Use .collect_schema().names() for LazyFrame
    assert _X_lazy.collect_schema().names() == ["col_a", "col_c"]
    assert _X_lazy.collect().height == 2


def test_predictor_target_missing_cols(
    available_cols_for_strategies: list[str],
):
    strategy = PredictorTargetCorrelationScope()
    task_bad_preds = create_task_for_strategy(
        "correlation",
        {"predictor_cols": ["non_existent"], "target_cols": ["col_a"]},
    )
    expected_error_pattern = r"Task 'task_strat_correlation', correlation: Missing columns specified in scope_options: \['non_existent'\] \(available: \['id', 'order_val', 'col_a', 'col_b', 'col_c'\]\)"
    with pytest.raises(ConfigError, match=expected_error_pattern):
        strategy.get_validated_options(task_bad_preds, available_cols_for_strategies)

    task_bad_target = create_task_for_strategy(
        "correlation",
        {"predictor_cols": ["col_a"], "target_cols": ["non_existent"]},
    )
    expected_error_pattern_target = r"Task 'task_strat_correlation', correlation: Missing columns specified in scope_options: \['non_existent'\] \(available: \['id', 'order_val', 'col_a', 'col_b', 'col_c'\]\)"
    with pytest.raises(ConfigError, match=expected_error_pattern_target):
        strategy.get_validated_options(task_bad_target, available_cols_for_strategies)


# --- General Strategy Tests ---
def test_get_scope_invalid():
    # Updated to include aliases in available list
    with pytest.raises(ConfigError) as exc_info:
        get_scope("invalid_strategy_name")

    error_msg = str(exc_info.value)
    assert "Unknown scope name: 'invalid_strategy_name'" in error_msg
    assert "Available:" in error_msg
    # Check that new names are present
    assert "each_column" in error_msg


def test_all_strategies_have_unique_names_and_are_testable():
    # We only care that unique scope classes have unique names.
    # Aliases in ALL_SCOPES mean the same class appears multiple times.
    unique_strategies = set(ALL_SCOPES.values())
    names = [s.scope_name for s in unique_strategies]
    assert len(names) == len(set(names)), (
        "Scope names are not unique among unique scope classes"
    )

    # Test instantiation for all registered names (including aliases)
    for name in ALL_SCOPES:
        instance = get_scope(name)
        assert isinstance(instance, tuple(unique_strategies))


# --- Additional coverage tests for edge cases ---


def test_column_range_with_empty_dataframe():
    """Test _get_column_range_slice with empty DataFrame (line 210-213)."""
    empty_df = pl.LazyFrame()
    strategy = SliceColumnIterativeScope()

    # Should handle empty DataFrame gracefully
    result = strategy._get_column_range_slice(empty_df, "col1,col2", "test_task")
    assert result.collect_schema().names() == []


def test_column_range_invalid_format_error():
    """Test _get_column_range_slice with invalid format (line 203-208)."""
    df = pl.LazyFrame({"A": [1, 2], "B": [3, 4]})
    strategy = SliceColumnIterativeScope()

    # Test missing comma
    with pytest.raises(ConfigError, match="Invalid column_range"):
        strategy._get_column_range_slice(df, "no_comma_here", "test_task")

    # Test empty column names
    with pytest.raises(ConfigError, match="Invalid column_range"):
        strategy._get_column_range_slice(df, ",", "test_task")


def test_column_range_start_column_not_found():
    """Test _get_column_range_slice when start column doesn't exist (line 215-218)."""
    df = pl.LazyFrame({"A": [1], "B": [2], "C": [3]})
    strategy = SliceColumnIterativeScope()

    with pytest.raises(ConfigError, match=r"Columns not found: \['nonexistent'\]"):
        strategy._get_column_range_slice(df, "nonexistent,B", "test_task")


def test_column_range_end_column_not_found():
    """Test _get_column_range_slice when end column doesn't exist (line 219-222)."""
    df = pl.LazyFrame({"A": [1], "B": [2], "C": [3]})
    strategy = SliceColumnIterativeScope()

    with pytest.raises(ConfigError, match=r"Columns not found: \['nonexistent'\]"):
        strategy._get_column_range_slice(df, "A,nonexistent", "test_task")


def test_column_range_start_after_end(caplog):
    """Test _get_column_range_slice when start is after end (line 224-227)."""
    df = pl.LazyFrame({"A": [1], "B": [2], "C": [3]})
    strategy = SliceColumnIterativeScope()

    import logging

    with caplog.at_level(logging.WARNING):
        result = strategy._get_column_range_slice(df, "C,A", "test_task")

    # Should return empty DataFrame
    assert result.collect_schema().names() == []

    # Should log warning
    assert any("Start 'C' after end 'A'" in record.message for record in caplog.records)


def test_partitioned_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = PartitionedScope()
    assert strategy.scope_name == "partitioned"
    assert ScopeCapability.PROVIDES_AGGREGATE_SLICE in strategy.provides_capabilities

    # Test valid options
    task = create_task_for_strategy("partitioned", {"partition_by": "col_b"})
    opts = strategy.get_validated_options(task, available_cols_for_strategies)
    assert isinstance(opts, PartitionedScopeOptions)
    assert opts.partition_by == "col_b"

    # Test slice generation
    slices = list(strategy.generate_slices(sample_lazyframe_for_strategies, task, opts))
    # col_b has values "x", "y", "z"
    assert len(slices) == 3

    # Check content of slices
    # x: rows 0, 2
    # y: rows 1, 4
    # z: row 3

    # Sort slices by partition value to ensure order
    slices.sort(key=lambda s: s[1]["col_b"])

    df_x, meta_x = slices[0]
    assert meta_x["col_b"] == "x"
    assert meta_x["partition_value"] == "x"
    assert df_x.collect().height == 2

    df_y, meta_y = slices[1]
    assert meta_y["col_b"] == "y"
    assert df_y.collect().height == 2

    df_z, meta_z = slices[2]
    assert meta_z["col_b"] == "z"
    assert df_z.collect().height == 1

    # Test invalid options (missing column)
    task_invalid = create_task_for_strategy(
        "partitioned", {"partition_by": "non_existent"}
    )
    with pytest.raises(ConfigError, match="not found"):
        strategy.get_validated_options(task_invalid, available_cols_for_strategies)


def test_sampled_strategy(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SampledScope()
    assert strategy.scope_name == "sampled"
    assert ScopeCapability.PROVIDES_FULL_DATASOURCE in strategy.provides_capabilities

    # Test valid options (n)
    task_n = create_task_for_strategy("sampled", {"n": 2, "seed": 42})
    opts_n = strategy.get_validated_options(task_n, available_cols_for_strategies)
    assert isinstance(opts_n, SampledScopeOptions)
    assert opts_n.n == 2

    slices_n = list(
        strategy.generate_slices(sample_lazyframe_for_strategies, task_n, opts_n)
    )
    assert len(slices_n) == 1
    df_n = slices_n[0][0].collect()
    assert df_n.height == 2

    # Test valid options (fraction)
    task_frac = create_task_for_strategy("sampled", {"fraction": 0.4, "seed": 42})
    opts_frac = strategy.get_validated_options(task_frac, available_cols_for_strategies)
    assert opts_frac.fraction == 0.4

    slices_frac = list(
        strategy.generate_slices(sample_lazyframe_for_strategies, task_frac, opts_frac)
    )
    assert len(slices_frac) == 1
    df_frac = slices_frac[0][0].collect()
    # 5 rows * 0.4 = 2 rows
    assert df_frac.height == 2

    # Test invalid options (both n and fraction)
    task_both = create_task_for_strategy("sampled", {"n": 2, "fraction": 0.5})
    with pytest.raises(ConfigError, match="Cannot specify both"):
        strategy.get_validated_options(task_both, available_cols_for_strategies)

    # Test invalid options (neither n nor fraction)
    task_none = create_task_for_strategy("sampled", {})
    with pytest.raises(ConfigError, match="Must specify either"):
        strategy.get_validated_options(task_none, available_cols_for_strategies)


@pytest.mark.parametrize(
    "options",
    [{"n": -1}, {"fraction": -0.01}, {"fraction": 1.01}, {"fraction": float("nan")}],
)
def test_sampled_strategy_rejects_out_of_range_sizes(options):
    task = create_task_for_strategy("sampled", options)
    with pytest.raises(ConfigError):
        SampledScope().get_validated_options(task, ["value"])


def test_grouped_and_partitioned_scopes_keep_null_groups():
    df = pl.DataFrame(
        {"group": ["A", None, None], "order": [1, 2, 3], "value": [10, 20, 30]}
    ).lazy()
    grouped_task = create_task_for_strategy(
        "per_group", {"group_by": "group", "order_by": "order"}
    )
    grouped = GroupedColumnIterativeScope()
    grouped_opts = grouped.get_validated_options(
        grouped_task, ["group", "order", "value"]
    )
    grouped_slices = list(grouped.generate_slices(df, grouped_task, grouped_opts))
    assert {
        meta["group_value"]: part.collect().height for part, meta in grouped_slices
    } == {
        None: 2,
        "A": 1,
    }

    partitioned_task = create_task_for_strategy(
        "partitioned", {"partition_by": "group"}
    )
    partitioned = PartitionedScope()
    partitioned_opts = partitioned.get_validated_options(
        partitioned_task, ["group", "order", "value"]
    )
    partitioned_slices = list(
        partitioned.generate_slices(df, partitioned_task, partitioned_opts)
    )
    assert {
        meta["partition_value"]: part.collect().height
        for part, meta in partitioned_slices
    } == {None: 2, "A": 1}


def test_legacy_and_correlation_helpers_keep_null_groups():
    df = pl.DataFrame(
        {"group": ["A", None, None], "order": [1, 2, 3], "x": [1, 2, 3], "y": [2, 4, 6]}
    ).lazy()
    assert {
        meta["id"]: part.collect().height
        for part, meta in vertical_iter(df, "group", "order")
    } == {
        None: 2,
        "A": 1,
    }
    assert {
        meta["group"]: pair[0].collect().height
        for pair, meta in impact(df, ["x"], ["y"], ["group"])
    } == {None: 2, "A": 1}

    task = create_task_for_strategy(
        "correlation",
        {"predictor_cols": ["x"], "target_cols": ["y"], "group_by": ["group"]},
    )
    scope = PredictorTargetCorrelationScope()
    opts = scope.get_validated_options(task, ["group", "order", "x", "y"])
    slices = list(scope.generate_slices(df, task, opts))
    assert {meta["group"]: pair[0].collect().height for pair, meta in slices} == {
        None: 2,
        "A": 1,
    }


def test_sampled_strategy_shorthands(
    sample_lazyframe_for_strategies: pl.LazyFrame,
    available_cols_for_strategies: list[str],
):
    strategy = SampledScope()
    # Create task with shorthands
    task = AnalysisTask(
        name="task_shorthand",
        dataset="ds",
        scope="sampled",
        sample_size=3,
        sample_seed=123,
    )
    # normalize_shorthands runs automatically

    opts = strategy.get_validated_options(task, available_cols_for_strategies)
    assert opts.n == 3
    assert opts.seed == 123
