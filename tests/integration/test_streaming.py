import polars as pl
import pytest

import quivra

print(f"DEBUG: quivra file: {quivra.__file__}")
from quivra.cli import run_pipeline
from quivra.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from quivra.errors import ExitCode
from quivra.metric_loader import discover_and_load_all_metrics


@pytest.fixture
def basic_config(tmp_path):
    # Load metrics
    discover_and_load_all_metrics()

    # Create a dummy CSV
    csv_path = tmp_path / "data.csv"
    pl.DataFrame({"col1": [1, 2, 3, None], "col2": [1.0, 2.0, 3.0, 4.0]}).write_csv(
        csv_path
    )

    cfg = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="test_ds", files=[FileSource(alias="main", path=str(csv_path))]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="task1",
                data_source_name="test_ds",
                scope="column_global",
                default_metrics=["column_mean", "column_null_percentage"],
            )
        ],
    )
    return cfg


def test_streaming_output(basic_config, tmp_path):
    output_path = tmp_path / "stream_output.parquet"

    results_df, exit_code, _ = run_pipeline(
        basic_config, stream_output_path=output_path
    )

    assert exit_code == ExitCode.SUCCESS
    # Streaming changes where records are written, not the semantic result
    # returned to callers.
    assert not results_df.is_empty()
    assert output_path.exists()

    # Read back the parquet file
    df = pl.read_parquet(output_path)
    assert not df.is_empty()
    assert "task_name" in df.columns
    assert "metric" in df.columns
    assert "value" in df.columns

    # Check content
    metrics = df["metric"].unique().to_list()
    assert "column_mean" in metrics
    assert "column_null_percentage" in metrics
    assert df.filter(pl.col("metric") == "column_mean").height == 2  # col1, col2
    assert df.filter(pl.col("metric") == "column_null_percentage").height == 2


def test_streaming_with_error(tmp_path):
    # Config with missing data source to trigger error
    cfg = RootConfig(
        data_sources=[],
        analysis_tasks=[
            AnalysisTask(
                name="task_fail",
                data_source_name="missing_ds",
                scope="column_global",
                default_metrics=["column_mean"],
            )
        ],
    )

    output_path = tmp_path / "stream_error.parquet"
    results_df, exit_code, _ = run_pipeline(cfg, stream_output_path=output_path)

    # Should still write errors to parquet
    assert not results_df.is_empty()
    assert output_path.exists()
    df = pl.read_parquet(output_path)
    assert not df.is_empty()
    assert "DATASOURCE_ERROR" in df["metric"].to_list()
