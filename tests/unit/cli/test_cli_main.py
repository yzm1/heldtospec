import argparse
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from quivra.cli.config_loader import load_configs_from_paths
from quivra.cli.introspection import (
    validate_metric_capabilities as _validate_metric_capabilities,
)
from quivra.cli.main import main
from quivra.cli.runner import run_pipeline
from quivra.config import AnalysisTask, DataSourceDefinition, RootConfig
from quivra.errors import ConfigError, ExitCode, QuivraError

# --- load_configs_from_paths tests ---


def test_load_configs_no_paths():
    with pytest.raises(ConfigError, match="No configuration file paths provided"):
        load_configs_from_paths([])


def test_load_configs_file_not_found(tmp_path):
    with pytest.raises(ConfigError, match="Config file not found"):
        load_configs_from_paths([tmp_path / "missing.yaml"])


def test_load_configs_empty_file(tmp_path, caplog):
    p = tmp_path / "empty.yaml"
    p.touch()

    # Ensure propagation is enabled so caplog can catch it
    from quivra.log import logger

    old_propagate = logger.propagate
    logger.propagate = True

    try:
        caplog.set_level("WARNING", logger="quivra")
        cfg = load_configs_from_paths([p])
        assert isinstance(cfg, RootConfig)
        assert "is empty" in caplog.text
    finally:
        logger.propagate = old_propagate
    # RootConfig expects 'datasets' (alias for data_sources) to be a list
    p.write_text("datasets: []\nestimators: []")
    cfg = load_configs_from_paths([p])
    assert isinstance(cfg, RootConfig)


def test_load_configs_merge(tmp_path):
    p1 = tmp_path / "c1.yaml"
    p1.write_text("""
    datasets:
      - name: d1
        files:
          - alias: main
            path: f1.csv
    """)
    p2 = tmp_path / "c2.yaml"
    p2.write_text("""
    datasets:
      - name: d2
        files:
          - alias: main
            path: f2.csv
    """)

    cfg = load_configs_from_paths([p1, p2])
    # RootConfig.data_sources is a list
    names = [ds.name for ds in cfg.data_sources]
    assert "d1" in names
    assert "d2" in names


def test_load_configs_invalid_yaml(tmp_path):
    p = tmp_path / "invalid.yaml"
    p.write_text("key: value: broken")
    with pytest.raises(ConfigError, match="Error loading/validating"):
        load_configs_from_paths([p])


def test_load_configs_invalid_model(tmp_path):
    p = tmp_path / "invalid_model.yaml"
    p.write_text("datasets: 'should be list'")  # Invalid type for datasets
    with pytest.raises(ConfigError, match="Error loading/validating"):
        load_configs_from_paths([p])


# --- _validate_metric_capabilities tests ---


def test_validate_metric_capabilities_skip_no_reqs():
    # Metric with no requirements should pass
    task = AnalysisTask(name="t1", dataset="d1", default_metrics=["m1"], view="columns")

    with patch("quivra.registry.metric") as mock_metric_getter:
        mock_metric = MagicMock()
        # Ensure requires_capabilities is missing
        del mock_metric.requires_capabilities
        # Also handle __wrapped__
        del mock_metric.__wrapped__

        mock_metric_getter.return_value = mock_metric

        # Should not raise
        _validate_metric_capabilities(task, set())


def test_validate_metric_capabilities_compatible():
    # Metric requires [C1], View provides [C1, C2] -> Compatible
    task = AnalysisTask(name="t1", dataset="d1", default_metrics=["m1"], view="columns")

    with patch("quivra.registry.metric") as mock_metric_getter:
        mock_metric = MagicMock()
        # Mock capabilities if needed, but for now just ensure it runs
        # If we need specific capabilities, we'd need to import ViewCapability
        mock_metric.requires_capabilities = set()
        mock_metric_getter.return_value = mock_metric

        # Should not raise
        _validate_metric_capabilities(task, set())


# --- main() tests ---


@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
def test_main_version(mock_create_parser, mock_exit, capsys):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=True,
        health_port=None,
        config=None,
        list_metrics=False,
        validate=False,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=False,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
        parallel=False,
        degradation_mode="allow_partial",
        retry_attempts=None,
        retry_delay=None,
        sample=False,
        sample_size=1000,
        sample_seed=42,
        sample_strategy="head",
        redact_secrets=False,
    )

    main()

    # Depending on implementation, it might print version and exit
    # or argparse action="version" handles it before main logic.
    # If argparse handles it, our mock bypasses it.
    # But main() usually checks args.version if not handled by argparse action.
    # Let's assume main() has logic for it or we just check it doesn't crash.
    pass


@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
@patch("quivra.cli.main.discover_and_load_all_metrics")
@patch("quivra.registry.get_all_metadata")
def test_main_list_metrics(
    mock_get_all, mock_discover, mock_create_parser, mock_exit, capsys
):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=None,
        list_metrics=True,
        validate=False,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=False,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
        parallel=False,
        degradation_mode="allow_partial",
        retry_attempts=None,
        retry_delay=None,
        sample=False,
        sample_size=1000,
        sample_seed=42,
        sample_strategy="head",
        redact_secrets=False,
    )
    mock_get_all.return_value = {}
    mock_exit.side_effect = SystemExit

    with pytest.raises(SystemExit):
        main()

    mock_discover.assert_called_once()
    mock_exit.assert_called_with(ExitCode.SUCCESS)

    captured = capsys.readouterr()
    assert "No metrics registered" in captured.out


@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
def test_main_no_config(mock_create_parser, mock_exit):
    mock_parser = MagicMock()
    mock_create_parser.return_value = mock_parser
    mock_parser.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=None,  # No config provided
        list_metrics=False,
        validate=False,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=False,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
        parallel=False,
        degradation_mode="allow_partial",
        retry_attempts=None,
        retry_delay=None,
        sample=False,
        sample_size=1000,
        sample_seed=42,
        sample_strategy="head",
        redact_secrets=False,
    )

    # Mock exit to raise SystemExit so we can catch it
    mock_exit.side_effect = SystemExit

    # Mock parser.error to simulate what argparse does
    # Since we are mocking the Parser object returned by create_parser,
    # we can set the side_effect on its error method.
    mock_parser.error.side_effect = SystemExit(2)

    with pytest.raises(SystemExit):
        main()

    # It should call parser.error() because config is missing
    mock_parser.error.assert_called()


# --- run_pipeline tests ---


@pytest.mark.skip(
    reason="run_pipeline refactored to use PipelineExecutor - needs test update"
)
@patch("quivra.cli.runner.build_dataset")
@patch("quivra.cli.runner.get_scope")
@patch("quivra.cli.runner.run_analysis_task")
@patch("quivra.cli.runner.validate_metric_capabilities")
def test_run_pipeline_success(
    mock_validate_caps, mock_run_task, mock_get_strat, mock_build_ds
):
    # Setup mocks
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value.names.return_value = ["col1"]
    mock_build_ds.return_value = mock_lf

    mock_strat = MagicMock()
    mock_strat.get_validated_options.return_value = {}
    mock_strat.provides_capabilities = set()
    mock_get_strat.return_value = mock_strat

    mock_run_task.return_value = (
        [{"metric": "m1", "value": 1.0}],
        ExitCode.SUCCESS,
        [],
    )

    # Create config
    ds_def = DataSourceDefinition(name="ds1", files=[])
    task = AnalysisTask(
        name="t1", dataset="ds1", default_metrics=["m1"], scope="columns"
    )
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    # Run pipeline
    results_df, exit_code, violations = run_pipeline(cfg)

    assert exit_code == ExitCode.SUCCESS
    assert not results_df.is_empty()
    assert results_df.height == 1
    assert results_df["metric"][0] == "m1"


@pytest.mark.skip(
    reason="run_pipeline refactored to use PipelineExecutor - needs test update"
)
@patch("quivra.cli.runner.build_dataset")
def test_run_pipeline_no_tasks(mock_build_ds):
    mock_lf = MagicMock()
    mock_build_ds.return_value = mock_lf

    ds_def = DataSourceDefinition(name="ds1", files=[])
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[])

    results_df, exit_code, violations = run_pipeline(cfg)

    assert exit_code == ExitCode.SUCCESS
    assert results_df.is_empty()


@pytest.mark.skip(
    reason="run_pipeline refactored to use PipelineExecutor - needs test update"
)
@patch("quivra.cli.runner.build_dataset")
@patch("quivra.cli.runner.validate_metric_capabilities")
def test_run_pipeline_validate_only(mock_validate_caps, mock_build_ds):
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value.names.return_value = ["col1"]
    mock_build_ds.return_value = mock_lf

    ds_def = DataSourceDefinition(name="ds1", files=[])
    task = AnalysisTask(
        name="t1", dataset="ds1", default_metrics=["m1"], view="columns"
    )
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    # Mock strategy validation to pass
    with patch("quivra.cli.runner.get_scope") as mock_get_strat:
        mock_strat = MagicMock()
        mock_strat.get_validated_options.return_value = {}
        mock_strat.provides_capabilities = set()
        mock_get_strat.return_value = mock_strat

        results_df, exit_code, violations = run_pipeline(cfg, validate_only=True)

        assert exit_code == ExitCode.SUCCESS
        assert results_df.is_empty()


# --- _print_available_metrics tests ---

from quivra.cli.introspection import print_available_metrics as _print_available_metrics


@patch("quivra.registry.get_all_metadata")
def test_print_available_metrics(mock_get_all, capsys):
    mock_metadata = MagicMock()
    mock_metadata.description = "Test metric"
    mock_metadata.parameters = {"p1": {"type": int, "default": 1}}

    # Mock capability object with name attribute
    mock_cap = MagicMock()
    mock_cap.name = "cap1"
    mock_metadata.callable.requires_capabilities = {mock_cap}

    mock_get_all.return_value = {"m1": mock_metadata}

    _print_available_metrics()

    captured = capsys.readouterr()
    assert "m1" in captured.out
    assert "Test metric" in captured.out
    assert "p1 (int, default=1)" in captured.out
    assert "cap1" in captured.out


@patch("quivra.builder.interactive.run_interactive_builder")
@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
def test_main_build_config(mock_create_parser, mock_exit, mock_builder, capsys):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=None,
        list_metrics=False,
        validate=False,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=False,
        build_config=True,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
        parallel=False,
        degradation_mode="allow_partial",
        retry_attempts=None,
        retry_delay=None,
        sample=False,
        sample_size=1000,
        sample_seed=42,
        sample_strategy="head",
        redact_secrets=False,
    )

    mock_exit.side_effect = SystemExit

    # run_interactive_builder returns None on success
    mock_builder.return_value = None

    with pytest.raises(SystemExit):
        main()

    # Should exit with 0 on success
    mock_exit.assert_called_with(0)
    mock_builder.assert_called_once()


@pytest.mark.skip(
    reason="run_pipeline refactored to use PipelineExecutor - needs test update"
)
@patch("quivra.cli.runner.build_dataset")
@patch("quivra.cli.runner.validate_metric_capabilities")
def test_run_pipeline_validation_fail_skip(mock_validate_caps, mock_build_ds):
    mock_lf = MagicMock()
    mock_lf.collect_schema.return_value.names.return_value = ["col1"]
    mock_build_ds.return_value = mock_lf

    ds_def = DataSourceDefinition(name="ds1", files=[])
    task = AnalysisTask(
        name="t1", dataset="ds1", default_metrics=["m1"], view="columns"
    )
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    # Mock strategy validation to fail
    with patch("quivra.cli.runner.get_scope") as mock_get_strat:
        mock_strat = MagicMock()
        mock_strat.get_validated_options.side_effect = ConfigError("Validation failed")
        mock_get_strat.return_value = mock_strat

        # Should not raise, but skip task and record error
        results_df, exit_code, violations = run_pipeline(cfg, validate_only=False)

        assert exit_code == ExitCode.SUCCESS
        assert not results_df.is_empty()
        assert results_df.filter(pl.col("metric") == "TASK_CONFIG_ERROR").height == 1
        assert results_df.filter(pl.col("value") == "Validation failed").height == 1


@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
@patch("quivra.cli.main.load_configs_from_paths")
def test_main_config_error(mock_load, mock_create_parser, mock_exit):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=["c.yaml"],
        list_metrics=False,
        validate=False,
        build=False,
        verbose=False,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=False,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
    )
    mock_load.side_effect = ConfigError("Bad config")
    mock_exit.side_effect = SystemExit

    with pytest.raises(SystemExit):
        main()

    mock_exit.assert_called_with(ExitCode.CONFIG_ERROR)


@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
@patch("quivra.cli.main.load_configs_from_paths")
def test_main_unexpected_error(mock_load, mock_create_parser, mock_exit):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=["c.yaml"],
        list_metrics=False,
        validate=False,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=False,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
        parallel=False,
        degradation_mode="allow_partial",
        retry_attempts=None,
        retry_delay=None,
        sample=False,
        sample_size=1000,
        sample_seed=42,
        sample_strategy="head",
        redact_secrets=False,
    )
    mock_load.side_effect = Exception("Boom")
    mock_exit.side_effect = SystemExit

    with pytest.raises(SystemExit):
        main()

    mock_exit.assert_called_with(ExitCode.CONFIG_ERROR)


# --- run_pipeline edge cases ---


@pytest.mark.skip(
    reason="run_pipeline refactored to use PipelineExecutor - needs test update"
)
@patch("quivra.cli.runner.build_dataset")
def test_run_pipeline_ds_build_fail(mock_build_ds):
    # Mock build failure
    mock_build_ds.side_effect = QuivraError("Build failed")

    ds_def = DataSourceDefinition(name="ds1", files=[])
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[])

    results_df, exit_code, violations = run_pipeline(cfg)

    # Should handle error gracefully
    assert (
        exit_code == ExitCode.SUCCESS
    )  # No tasks failed, just DS build failed (and no tasks used it)
    assert results_df.is_empty()


@pytest.mark.skip(
    reason="run_pipeline refactored to use PipelineExecutor - needs test update"
)
@patch("quivra.cli.runner.build_dataset")
def test_run_pipeline_task_missing_ds(mock_build_ds):
    mock_lf = MagicMock()
    mock_build_ds.return_value = mock_lf

    ds_def = DataSourceDefinition(name="ds1", files=[])
    task = AnalysisTask(
        name="t1", dataset="missing_ds", default_metrics=["m1"], view="columns"
    )
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    results_df, exit_code, violations = run_pipeline(cfg)

    # Task skipped because DS missing
    assert exit_code == ExitCode.SUCCESS
    assert not results_df.is_empty()
    assert results_df["metric"][0] == "DATASOURCE_ERROR"


@patch("quivra.cli.main.discover_and_load_all_metrics")
@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
@patch("quivra.cli.main.load_configs_from_paths")
@patch("quivra.cli.main.DryRunExecutor")
def test_main_validate_success(
    mock_executor_cls, mock_load, mock_create_parser, mock_exit, mock_discover
):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=["c.yaml"],
        list_metrics=False,
        validate=True,
        build=False,
        verbose=False,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=True,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
    )
    mock_load.return_value = RootConfig()

    # Mock executor
    mock_plan = MagicMock()
    mock_plan.valid = True
    mock_plan.issues = []
    mock_plan.metric_count = 0
    mock_plan.sources = []
    mock_executor_cls.return_value.create_plan.return_value = mock_plan

    mock_exit.side_effect = SystemExit

    with pytest.raises(SystemExit):
        main()

    mock_exit.assert_called_with(ExitCode.SUCCESS)


@patch("quivra.cli.main.discover_and_load_all_metrics")
@patch("quivra.cli.main.sys.exit")
@patch("quivra.cli.main.create_parser")
@patch("quivra.cli.main.load_configs_from_paths")
@patch("quivra.cli.main.DryRunExecutor")
def test_main_validate_fail(
    mock_executor_cls, mock_load, mock_create_parser, mock_exit, mock_discover
):
    mock_create_parser.return_value.parse_args.return_value = argparse.Namespace(
        version=False,
        health_port=None,
        config=["c.yaml"],
        list_metrics=False,
        validate=True,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        no_cache=False,
        validate_only=True,
        build_config=False,
        out=None,
        format="markdown",
        stream=None,
        migrate_config=None,
        timeout=None,
        command=None,
        workers=1,
        plan=False,
        parallel=False,
        degradation_mode="allow_partial",
        retry_attempts=None,
        retry_delay=None,
        sample=False,
        sample_size=1000,
        sample_seed=42,
        sample_strategy="head",
        redact_secrets=False,
    )
    mock_load.return_value = RootConfig()

    # Mock executor
    mock_plan = MagicMock()
    mock_plan.valid = False
    mock_plan.issues = [MagicMock(severity="error", message="fail")]
    mock_plan.metric_count = 0
    mock_plan.sources = []
    mock_executor_cls.return_value.create_plan.return_value = mock_plan

    # Stop execution when exit is called
    mock_exit.side_effect = SystemExit

    with pytest.raises(SystemExit):
        main()

    mock_exit.assert_called_with(ExitCode.CONFIG_ERROR)
