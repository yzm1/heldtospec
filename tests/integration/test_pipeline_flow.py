import polars as pl

from quivra.cli import load_configs_from_paths
from quivra.cli import run_pipeline
from quivra.registry import register


# --- Dummy Metrics ---
@register
class RowCount:
    name = "row_count"

    def __call__(self, df: pl.LazyFrame):
        try:
            return df.collect().height
        except:
            return 0


@register
class FailMetric:
    name = "fail_metric"

    def __call__(self, df: pl.LazyFrame):
        raise ValueError("Metric failed intentionally")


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
    default_metrics: [row_count]
"""
    cfg_path = config_file_factory("test_simple.yaml", cfg_content)
    cfg = load_configs_from_paths([cfg_path])
    results_df = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    # vertical-multi applies metric to each column (5 cols in sample_csv_path)
    assert results_df.height == 5  # FIXED: Expect 5 rows
    # Check first row as example
    assert results_df.item(0, "estimator") == "e1"
    assert results_df.item(0, "metric") == "row_count"
    assert results_df.item(0, "value") == 4


def test_pipeline_metric_failure(config_file_factory, sample_csv_path):
    cfg_content = f"""
datasets:
  - name: d1
    files: [{{alias: f1, path: "{str(sample_csv_path)}"}}]
estimators:
  - name: e_fail
    dataset: d1
    view: vertical-multi
    default_metrics: [fail_metric]
"""
    cfg_path = config_file_factory("test_fail.yaml", cfg_content)
    cfg = load_configs_from_paths([cfg_path])
    results_df = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    assert results_df.height == 5  # FIXED: Expect 5 rows (one for each column failure)
    assert results_df.item(0, "estimator") == "e_fail"
    assert results_df.item(0, "metric") == "fail_metric"
    assert "ERROR: Metric 'fail_metric' failed: Metric failed intentionally" in str(
        results_df.item(0, "value")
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
      - cols: ["^value.*$"]
        metrics: [row_count]
"""
    cfg_path = config_file_factory("test_regex.yaml", cfg_content)
    cfg = load_configs_from_paths([cfg_path])
    results_df = run_pipeline(cfg)

    assert isinstance(results_df, pl.DataFrame)
    assert results_df.height == 2
    assert results_df["metric"].to_list() == ["row_count", "row_count"]
    assert results_df["value"].to_list() == [4, 4]
    assert set(results_df["column"].to_list()) == {"value1", "value2"}
