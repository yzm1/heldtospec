# tests/integration/test_pipeline_flow.py
import re

import polars as pl
import pytest

from quivra.capabilities import ScopeCapability  # Import for test metrics
from quivra.cli.main import load_configs_from_paths, run_pipeline
from quivra.config import RootConfig  # For type hinting
from quivra.errors import ConfigError
from quivra.registry import _REGISTRY, register


# --- Test-specific Metrics with Capabilities ---
@pytest.fixture(autouse=True)
def manage_integration_test_metrics():
    original_registry = _REGISTRY.copy()
    _REGISTRY.clear()

    @register
    class IntTestRowCount:
        name = "integration_row_count"
        requires_capabilities = {
            ScopeCapability.ITERATES_OVER_COLUMNS
        }  # Example capability

        def __call__(self, df: pl.LazyFrame) -> int:
            # This metric is called for each column by column_global strategy.
            # The df it receives is a single-column projection of the original.
            # df.collect().height will give the correct total row count.
            return df.collect().height

    @register
    class IntTestColName:
        name = "integration_col_name"
        requires_capabilities = {ScopeCapability.ITERATES_OVER_COLUMNS}

        def __call__(self, df: pl.LazyFrame) -> str:
            # df will be a single-column frame here
            columns = df.collect_schema().names()
            return columns[0] if columns else "NO_COLS"

    @register
    class IntTestSliceAggregateSum:
        name = "integration_slice_sum"
        requires_capabilities = {ScopeCapability.PROVIDES_AGGREGATE_SLICE}

        def __call__(self, df: pl.LazyFrame) -> float:
            # Sums all numeric columns in the slice
            sum_val = 0.0
            collected_df = df.collect()
            for col in collected_df.columns:
                if collected_df[col].dtype.is_numeric():
                    sum_val += collected_df[col].sum() or 0.0
            return sum_val

    @register
    class IntTestFailMetric:
        name = "integration_fail_metric"
        requires_capabilities = {
            ScopeCapability.PROVIDES_FULL_DATASOURCE
        }  # Generic capability

        def __call__(self, df: pl.LazyFrame):
            raise ValueError("Integration metric failed intentionally")

    yield
    _REGISTRY.clear()
    _REGISTRY.update(original_registry)


# --- Tests ---
def test_pipeline_column_global(config_file_factory, sample_csv_path):
    _csv = str(sample_csv_path).replace("\\", "/")
    cfg_content = f"""
data_sources:
  - name: d1
    files: [{{alias: f1, path: "{_csv}"}}]
analysis_tasks:
  - name: task_col_global
    dataset: d1 # Alias for data_source_name
    view: column_global # Alias for data_view_strategy
    # strategy_options: {{}} # Implicitly empty for column_global
    default_metrics: [integration_row_count, integration_col_name]
"""
    cfg_path = config_file_factory("test_col_global.yaml", cfg_content)
    cfg: RootConfig = load_configs_from_paths([cfg_path])
    results_df, exit_code, _ = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    # 5 columns in sample_csv_path, 2 metrics each = 10 results
    assert results_df.height == 10

    task_results = results_df.filter(pl.col("task_name") == "task_col_global")
    assert task_results.height == 10

    # Check row_count metric (applied to each of the 5 columns)
    rc_results = task_results.filter(pl.col("metric") == "integration_row_count")
    assert rc_results.height == 5
    # Values in results_df["value"] can be strings, so cast to int for comparison
    assert all(
        int(val) == 4 for val in rc_results["value"].to_list()
    )  # 4 rows in sample_csv

    # Check col_name metric
    cn_results = task_results.filter(pl.col("metric") == "integration_col_name")
    assert cn_results.height == 5
    original_cols = pl.read_csv(
        sample_csv_path
    ).columns  # Correctly get original columns
    assert sorted(cn_results["value"].to_list()) == sorted(original_cols)
    # The "column" field in results should also match the original column names for this strategy
    assert sorted(cn_results["column"].to_list()) == sorted(original_cols)


def test_pipeline_slice_aggregate(config_file_factory, sample_csv_path):
    _csv = str(sample_csv_path).replace("\\", "/")
    cfg_content = f"""
data_sources:
  - name: d1
    files: [{{alias: f1, path: "{_csv}"}}] # id, group, value1, value2, text
analysis_tasks:
  - name: task_slice_agg
    dataset: d1
    view: slice_aggregate
    strategy_options:
      column_range: "value1,value2" # Selects value1, value2
    default_metrics: [integration_slice_sum]
"""
    cfg_path = config_file_factory("test_slice_agg.yaml", cfg_content)
    cfg: RootConfig = load_configs_from_paths([cfg_path])
    results_df, exit_code, _ = run_pipeline(cfg)

    assert results_df.height == 1
    result_row = results_df.row(0, named=True)
    assert result_row["task_name"] == "task_slice_agg"
    assert result_row["metric"] == "integration_slice_sum"
    assert (
        result_row["column"] == "value1,value2"
    )  # From meta_info.column_range_applied
    # value1: [10, 12, 100, 105] -> sum = 227
    # value2: [0.1, 0.2, None, 0.4] -> sum = 0.7 (None is 0)
    # Total sum = 227 + 0.7 = 227.7
    # The value from the DataFrame might be a string, ensure comparison is robust
    assert float(result_row["value"]) == pytest.approx(227.7)


def test_pipeline_grouped_column_iterative(config_file_factory, sample_csv_path):
    _csv = str(sample_csv_path).replace("\\", "/")
    cfg_content = f"""
data_sources:
  - name: d1
    files: [{{alias: f1, path: "{_csv}"}}] # id, group, value1, value2, text
analysis_tasks:
  - name: task_grouped_iter
    dataset: d1
    view: grouped_column_iterative
    strategy_options:
      id_col: "group"
      order_col: "id"
    default_metrics: [integration_row_count] # Applied to each column within each group unless overridden
    column_metrics:
      - cols: ["value1"] # Only for value1 column
        metrics: [integration_col_name] # This will override default_metrics for "value1"
"""
    cfg_path = config_file_factory("test_grouped.yaml", cfg_content)
    cfg: RootConfig = load_configs_from_paths([cfg_path])
    results_df, exit_code, _ = run_pipeline(cfg)

    # sample_csv_path has 2 groups 'A' and 'B', each with 2 rows. 5 columns total.
    # Columns: id, group, value1, value2, text
    # Group A (2 rows):
    #   - integration_row_count on id, group, value2, text (4 results, value 2 each)
    #   - integration_col_name on value1 (1 result, value "value1")
    #   Total for Group A = 4 + 1 = 5
    # Group B (2 rows):
    #   - integration_row_count on id, group, value2, text (4 results, value 2 each)
    #   - integration_col_name on value1 (1 result, value "value1")
    #   Total for Group B = 4 + 1 = 5
    # Total results: 5 + 5 = 10
    assert results_df.height == 10  # Corrected from 12

    task_results = results_df.filter(pl.col("task_name") == "task_grouped_iter")

    # Check group A results
    group_A_results = task_results.filter(
        pl.col("group") == "A"
    )  # Meta info adds id_col
    assert group_A_results.height == 5  # Corrected from 6

    rc_A_results = group_A_results.filter(pl.col("metric") == "integration_row_count")
    assert rc_A_results.height == 4  # Applied to 4 columns (id, group, value2, text)
    assert all(
        int(val) == 2 for val in rc_A_results["value"].to_list()
    )  # Each group has 2 rows

    cn_A_results = group_A_results.filter(pl.col("metric") == "integration_col_name")
    assert cn_A_results.height == 1  # Applied only to value1
    assert cn_A_results["value"].item() == "value1"
    assert cn_A_results["column"].item() == "value1"

    # Check group B results (similar logic)
    group_B_results = task_results.filter(pl.col("group") == "B")
    assert group_B_results.height == 5  # Corrected from 6
    rc_B_results = group_B_results.filter(pl.col("metric") == "integration_row_count")
    assert rc_B_results.height == 4
    assert all(int(val) == 2 for val in rc_B_results["value"].to_list())


def test_pipeline_metric_failure_propagates(config_file_factory, sample_csv_path):
    _csv = str(sample_csv_path).replace("\\", "/")
    cfg_content = f"""
data_sources:
  - name: d1
    files: [{{alias: f1, path: "{_csv}"}}]
analysis_tasks:
  - name: task_metric_fail
    dataset: d1
    view: column_global
    default_metrics: [integration_fail_metric]
"""
    cfg_path = config_file_factory("test_metric_fail.yaml", cfg_content)
    cfg: RootConfig = load_configs_from_paths([cfg_path])
    results_df, exit_code, _ = run_pipeline(cfg)

    # 5 error results (one per column) + 1 summary error row = 6 total
    assert results_df.height == 6
    assert results_df.filter(pl.col("metric") == "TASK_EXECUTION_ERROR").height == 1
    assert "DATASOURCE_ERROR" not in results_df["metric"].to_list()
    # Filter to just the metric error rows (exclude the summary error row)
    failed_values = results_df.filter(
        (pl.col("task_name") == "task_metric_fail")
        & (pl.col("metric") == "integration_fail_metric")
    )["value"].to_list()
    for val in failed_values:
        # The error message from MetricError includes the original exception's message
        assert (
            "ERROR: Metric 'integration_fail_metric' failed: Integration metric failed intentionally"
            in str(val)
        )


def test_pipeline_metric_capability_mismatch(config_file_factory, sample_csv_path):
    """Test that a metric requiring PROVIDES_AGGREGATE_SLICE fails with column_global."""
    _csv = str(sample_csv_path).replace("\\", "/")
    cfg_content = f"""
data_sources:
  - name: d1
    files: [{{alias: f1, path: "{_csv}"}}]
analysis_tasks:
  - name: task_cap_mismatch
    dataset: d1
    view: column_global # Provides ITERATES_OVER_COLUMNS, PROVIDES_FULL_DATASOURCE
    default_metrics: [integration_slice_sum] # Requires PROVIDES_AGGREGATE_SLICE
"""
    cfg_path = config_file_factory("test_cap_mismatch.yaml", cfg_content)
    cfg: RootConfig = load_configs_from_paths([cfg_path])

    # Expect ConfigError during validation phase of run_pipeline.
    # Capabilities are rendered as SORTED LISTS, not sets: the previous regex
    # matched set syntax (\{'a', 'b'\}), whose element order varies between
    # processes, so the same misconfiguration produced a different message on
    # every run.
    expected_regex = (
        r"Task 'task_cap_mismatch': Metric 'integration_slice_sum' needs "
        r"\['PROVIDES_AGGREGATE_SLICE'\], not fully provided by scope "
        r"'column_global' \(provides \[.*?\]\)\. "
        r"Missing: \['PROVIDES_AGGREGATE_SLICE'\]\."
    )
    with pytest.raises(ConfigError, match=expected_regex):
        run_pipeline(cfg, validate_only=True)  # Test validation first

    # If not validate_only, it should still fail and produce an error result
    results_df, exit_code, _ = run_pipeline(cfg, validate_only=False)
    assert results_df.height == 1  # One error for the task setup
    assert "TASK_CONFIG_ERROR" in results_df["metric"].to_list()
    # Check that the error message in the 'value' column matches the expected pattern
    assert re.search(expected_regex, results_df["value"].item(0))
