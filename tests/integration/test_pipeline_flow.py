# tests/integration/test_pipeline_flow.py
import polars as pl
import pytest  # Import pytest for fixtures

from quivra.cli import load_configs_from_paths, run_pipeline
from quivra.registry import _REGISTRY, register  # Import registry and its dict

# --- Setup/Teardown for metrics defined here ---
# These metrics are only for this test module.


@pytest.fixture(autouse=True)
def manage_integration_test_metrics():
    """Register metrics needed for this module and clear afterwards."""
    # Clear any metrics from other modules first
    original_registry = _REGISTRY.copy()
    _REGISTRY.clear()

    @register
    class IntTestRowCount:  # Use unique name to avoid conflict
        name = "integration_row_count"

        def __call__(self, df: pl.LazyFrame):
            try:
                return df.collect().height
            except:
                return 0

    @register
    class IntTestFailMetric:  # Use unique name
        name = "integration_fail_metric"

        def __call__(self, df: pl.LazyFrame):
            raise ValueError("Integration metric failed intentionally")

    yield  # Run tests

    # Clean up metrics registered specifically for this module
    _REGISTRY.clear()
    # Restore original registry content if needed, though usually tests run isolated
    # _REGISTRY.update(original_registry)


# --- Tests ---
def test_simple_pipeline_run(config_file_factory, sample_csv_path):
    cfg_content = f"""
datasets:
  - name: d1
    files: [{{alias: f1, path: "{str(sample_csv_path)}"}}]
estimators:
  - name: e1
    dataset: d1
    view: vertical-multi
    default_metrics: [integration_row_count] # Use the metric registered in this module
"""
    cfg_path = config_file_factory("test_simple.yaml", cfg_content)
    cfg = load_configs_from_paths([cfg_path])
    # run_pipeline calls discover_and_load_all_metrics internally via cli.py
    # which *should* load the core metrics from src/metrics.
    # The metrics defined here are registered *after* that initial load when pytest imports this file.
    results_df = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    assert results_df.height == 5  # 5 columns in sample_basic.csv
    assert results_df.item(0, "estimator") == "e1"
    assert results_df.item(0, "metric") == "integration_row_count"
    assert results_df.item(0, "value") == 4  # sample_basic.csv has 4 rows


def test_pipeline_metric_failure(config_file_factory, sample_csv_path):
    cfg_content = f"""
datasets:
  - name: d1
    files: [{{alias: f1, path: "{str(sample_csv_path)}"}}]
estimators:
  - name: e_fail
    dataset: d1
    view: vertical-multi
    default_metrics: [integration_fail_metric] # Use the failing metric from this module
"""
    cfg_path = config_file_factory("test_fail.yaml", cfg_content)
    cfg = load_configs_from_paths([cfg_path])
    results_df = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    assert results_df.height == 5
    assert results_df.item(0, "estimator") == "e_fail"
    assert results_df.item(0, "metric") == "integration_fail_metric"
    # Check for the specific error message wrapped by the registry
    assert (
        "ERROR: Metric 'integration_fail_metric' failed: Integration metric failed intentionally"
        in str(results_df.item(0, "value"))
    )


def test_pipeline_column_metrics_regex(config_file_factory, sample_csv_path):
    cfg_content = f"""
datasets:
  - name: d1
    files: [{{alias: f1, path: "{str(sample_csv_path)}"}}]
estimators:
  - name: e_regex
    dataset: d1
    view: vertical-multi
    default_metrics: []
    column_metrics:
      - cols: ["^value.*$"] # Matches value1, value2
        metrics: [integration_row_count]
"""
    cfg_path = config_file_factory("test_regex.yaml", cfg_content)
    cfg = load_configs_from_paths([cfg_path])
    results_df = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    assert results_df.height == 2
    assert results_df["metric"].to_list() == [
        "integration_row_count",
        "integration_row_count",
    ]
    assert results_df["value"].to_list() == [
        4,
        4,
    ]  # Row count is 4 for both value columns
    assert set(results_df["column"].to_list()) == {"value1", "value2"}
