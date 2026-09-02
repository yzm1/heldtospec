import polars as pl
import pytest

from heldtospec.capabilities import ScopeCapability
from heldtospec.config import AnalysisTask
from heldtospec.errors import ConfigError
from heldtospec.scopes.strategies import PartitionedScope, PartitionedScopeOptions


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
    scope_name_arg: str, options: dict, data_source_arg: str = "ds_strat_test"
) -> AnalysisTask:
    return AnalysisTask(
        name=f"task_strat_{scope_name_arg}",
        data_source_name=data_source_arg,
        scope=scope_name_arg,
        scope_options=options,
        default_metrics=[],
        column_metrics=[],
    )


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
