import argparse
from importlib import import_module
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.capabilities import MetricInputMode, ScopeCapability
from heldtospec.cli.config_loader import load_configs_from_paths
from heldtospec.cli.introspection import (
    validate_metric_capabilities as _validate_metric_capabilities,
)
from heldtospec.cli.main import main
from heldtospec.cli.runner import run_pipeline
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.errors import ConfigError, ExitCode
from heldtospec.registry import MetricMetadata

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
    from heldtospec.log import logger

    old_propagate = logger.propagate
    logger.propagate = True

    try:
        caplog.set_level("WARNING", logger="heldtospec")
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
    # A YAML *parse* failure is not a schema ValidationError, so it keeps the
    # generic loader message rather than the field-level one.
    with pytest.raises(ConfigError, match="Error loading/validating"):
        load_configs_from_paths([p])


def test_load_configs_invalid_model(tmp_path):
    p = tmp_path / "invalid_model.yaml"
    p.write_text("datasets: 'should be list'")  # Invalid type for datasets
    with pytest.raises(ConfigError, match="Invalid configuration in"):
        load_configs_from_paths([p])


# --- _validate_metric_capabilities tests ---


# These two mocked `heldtospec.registry.metric` and set `requires_capabilities` on
# the mock - the attribute the capability check used to read. `register()`
# never sets that attribute; capabilities live on the registry metadata. So
# the check saw None for every metric and skipped it, and these tests passed
# while validating nothing. They now register real metrics and assert the same
# intent against the real registry.


@pytest.fixture
def isolated_registry():
    from heldtospec import registry as registry_mod

    saved = registry_mod._REGISTRY.copy()
    yield registry_mod
    registry_mod._REGISTRY.clear()
    registry_mod._REGISTRY.update(saved)


def test_validate_metric_capabilities_skip_no_reqs(isolated_registry):
    """A metric that declares no capabilities is always compatible."""
    from heldtospec.metric_result import MetricResult

    @isolated_registry.register()
    def no_caps_metric(df):
        return MetricResult(value=1)

    task = AnalysisTask(
        name="t1", dataset="d1", default_metrics=["no_caps_metric"], view="columns"
    )
    _validate_metric_capabilities(task, set())  # must not raise


def test_validate_metric_capabilities_compatible(isolated_registry):
    """Requirements satisfied by the scope must be accepted."""
    from heldtospec.capabilities import ScopeCapability
    from heldtospec.metric_result import MetricResult

    @isolated_registry.register(capabilities={ScopeCapability.ITERATES_OVER_COLUMNS})
    def needs_columns(df):
        return MetricResult(value=1)

    task = AnalysisTask(
        name="t1", dataset="d1", default_metrics=["needs_columns"], view="columns"
    )
    _validate_metric_capabilities(
        task, {ScopeCapability.ITERATES_OVER_COLUMNS}
    )  # must not raise


def test_validate_metric_capabilities_rejects_missing(isolated_registry):
    """The case the check exists for - and never once caught."""
    from heldtospec.capabilities import ScopeCapability
    from heldtospec.errors import ConfigError
    from heldtospec.metric_result import MetricResult

    @isolated_registry.register(capabilities={ScopeCapability.ITERATES_OVER_COLUMNS})
    def needs_columns_strict(df):
        return MetricResult(value=1)

    task = AnalysisTask(
        name="t1",
        dataset="d1",
        default_metrics=["needs_columns_strict"],
        view="columns",
    )
    with pytest.raises(ConfigError, match="not fully provided by scope"):
        _validate_metric_capabilities(task, set())


def test_validate_metric_capabilities_rejects_unknown_metric(isolated_registry):
    """An unknown metric must fail from here.

    Unlike validator.py, which swallows this because a dedicated existence
    check runs beside it, this path has no companion check - so swallowing it
    silently stopped configs naming a nonexistent metric from failing at all.
    """
    from heldtospec.errors import ConfigError

    task = AnalysisTask(
        name="t1", dataset="d1", default_metrics=["not_registered"], view="columns"
    )
    with pytest.raises(ConfigError, match="not_registered"):
        _validate_metric_capabilities(task, set())


# --- main() tests ---


def create_mock_args(**kwargs):
    defaults = dict(
        version=False,
        health_port=None,
        config=None,
        list_metrics=False,
        validate=False,
        build=False,
        verbose=0,
        quiet=False,
        log_level=None,
        log_format="text",
        redact_secrets=False,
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
        overrides=None,
        explain=False,
        streaming=False,
        polars_threads=None,
    )
    defaults.update(kwargs)
    return argparse.Namespace(**defaults)


def test_main_version(capsys):
    """--version must report the real package version.

    It was hardcoded to "0.2.0" while the package shipped 0.3.0; the previous
    version of this test mocked the parser out and asserted nothing.
    """
    from heldtospec import __version__
    from heldtospec.cli.parser import create_parser

    parser = create_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args(["--version"])

    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "discover_and_load_all_metrics")
@patch("heldtospec.registry.get_all_metadata")
def test_main_list_metrics(
    mock_get_all,
    mock_discover,
    mock_create_parser,
    mock_configure_logging,
    mock_cleanup,
    capsys,
):
    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        list_metrics=True
    )
    mock_get_all.return_value = {}

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0

    mock_discover.assert_called_once()
    captured = capsys.readouterr()
    assert "No metrics registered" in captured.out


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
def test_main_no_config(mock_create_parser, mock_configure_logging, mock_cleanup):
    mock_parser = MagicMock()
    mock_create_parser.return_value = mock_parser
    mock_parser.parse_args.return_value = create_mock_args(config=None)
    mock_parser.error.side_effect = SystemExit(2)

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2
    assert mock_parser.error.called


# --- run_pipeline tests ---


def test_run_pipeline_success(tmp_path, isolated_registry):
    from heldtospec.metric_result import MetricResult

    @isolated_registry.register(input_mode=MetricInputMode.SLICE)
    def m1(df):
        return MetricResult(value=df.select(pl.len()).collect().item())

    csv_path = tmp_path / "input.csv"
    csv_path.write_text("col1\n1\n")
    ds_def = DataSourceDefinition(
        name="ds1", files=[FileSource(alias="input", path=str(csv_path))]
    )
    task = AnalysisTask(name="t1", dataset="ds1", default_metrics=["m1"], scope="table")
    cfg = RootConfig(data_sources=[ds_def], analysis_tasks=[task])

    # Run pipeline
    progress_updates = []
    results_df, exit_code, violations = run_pipeline(
        cfg,
        on_progress=lambda current, total: progress_updates.append((current, total)),
    )

    assert exit_code == ExitCode.SUCCESS
    assert not results_df.is_empty()
    assert results_df.height == 1
    assert results_df["metric"][0] == "m1"
    assert progress_updates == [(1, -1)]


def test_run_pipeline_with_a_task_but_no_checks_fails_preflight(tmp_path):
    csv_path = tmp_path / "input.csv"
    csv_path.write_text("col1\n1\n")
    cfg = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="ds1", files=[FileSource(alias="input", path=str(csv_path))]
            )
        ],
        analysis_tasks=[AnalysisTask(name="t1", dataset="ds1", scope="table")],
    )

    with pytest.raises(ConfigError, match="defines no metric checks"):
        run_pipeline(cfg)


# --- _print_available_metrics tests ---

from heldtospec.cli.introspection import (
    print_available_metrics as _print_available_metrics,
)


@patch("heldtospec.registry.get_all_metadata")
def test_print_available_metrics(mock_get_all, capsys):
    mock_metadata = MetricMetadata(
        callable=lambda: None,
        name="m1",
        description="Test metric",
        parameters={"p1": {"type": int, "default": 1}},
        capabilities={ScopeCapability.PROVIDES_AGGREGATE_SLICE},
        input_mode=MetricInputMode.SLICE,
    )

    mock_get_all.return_value = {"m1": mock_metadata}

    _print_available_metrics()

    captured = capsys.readouterr()
    assert "m1" in captured.out
    assert "Test metric" in captured.out
    assert "p1 (int, default=1)" in captured.out
    assert "PROVIDES_AGGREGATE_SLICE" in captured.out
    assert "slice" in captured.out


@patch("heldtospec.builder.interactive.run_interactive_builder")
@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
def test_main_build_config(
    mock_create_parser, mock_configure_logging, mock_cleanup, mock_builder, capsys
):
    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        build_config=True
    )
    mock_builder.return_value = None

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0
    mock_builder.assert_called_once()


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "load_configs_from_paths")
def test_main_config_error(
    mock_load, mock_create_parser, mock_configure_logging, mock_cleanup
):
    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        config=["c.yaml"]
    )
    mock_load.side_effect = ConfigError("Bad config")

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == ExitCode.CONFIG_ERROR


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "load_configs_from_paths")
def test_main_unexpected_error(
    mock_load, mock_create_parser, mock_configure_logging, mock_cleanup
):
    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        config=["c.yaml"]
    )
    mock_load.side_effect = Exception("Boom")

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == ExitCode.CONFIG_ERROR


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "discover_and_load_all_metrics")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "load_configs_from_paths")
def test_main_applies_runtime_logging_config(
    mock_load,
    mock_create_parser,
    mock_configure_logging,
    mock_discover,
    mock_cleanup,
):
    """Explicit runtime logging values must reach the logging subsystem."""
    from heldtospec.config.models import RuntimeConfig

    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        config=["c.yaml"], show_resolved=True, log_format=None
    )
    config = _config_with_one_task()
    config.runtime = RuntimeConfig(logging={"level": "warning", "format": "json"})
    mock_load.return_value = config

    with pytest.raises(SystemExit) as exc:
        main()

    assert exc.value.code == 0
    assert mock_configure_logging.call_count == 2
    assert mock_configure_logging.call_args.kwargs["level_name"] == "WARNING"
    assert mock_configure_logging.call_args.kwargs["log_format"] == "json"


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "discover_and_load_all_metrics")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "load_configs_from_paths")
def test_main_cli_logging_overrides_runtime_logging(
    mock_load,
    mock_create_parser,
    mock_configure_logging,
    mock_discover,
    mock_cleanup,
):
    """Explicit CLI logging choices take precedence over the config file."""
    from heldtospec.config.models import RuntimeConfig

    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        config=["c.yaml"],
        show_resolved=True,
        log_level="ERROR",
        log_format="text",
    )
    config = _config_with_one_task()
    config.runtime = RuntimeConfig(logging={"level": "warning", "format": "json"})
    mock_load.return_value = config

    with pytest.raises(SystemExit) as exc:
        main()

    assert exc.value.code == 0
    assert mock_configure_logging.call_args.kwargs["level_name"] == "ERROR"
    assert mock_configure_logging.call_args.kwargs["log_format"] == "text"


def _config_with_one_task() -> RootConfig:
    """The smallest config that is not "nothing to check"."""
    from heldtospec.config.models import AnalysisTask

    return RootConfig(
        analysis_tasks=[
            AnalysisTask(name="t", data_source_name="s", scope="each_column")
        ]
    )


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "discover_and_load_all_metrics")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "load_configs_from_paths")
@patch.object(import_module("heldtospec.cli.main"), "DryRunExecutor")
def test_main_validate_success(
    mock_executor_cls,
    mock_load,
    mock_create_parser,
    mock_configure_logging,
    mock_discover,
    mock_cleanup,
):
    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        config=["c.yaml"], validate_only=True
    )
    # Not a bare RootConfig(): a config with no analysis tasks is now
    # rejected up front (it would check nothing and report success), so an
    # empty one would make these tests pass without reaching DryRunExecutor.
    mock_load.return_value = _config_with_one_task()

    mock_plan = MagicMock()
    mock_plan.valid = True
    mock_plan.issues = []
    mock_plan.metric_count = 5

    mock_executor = mock_executor_cls.return_value
    mock_executor.create_plan.return_value = mock_plan

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 0


@patch.object(import_module("heldtospec.cli.main"), "cleanup_registry")
@patch.object(import_module("heldtospec.cli.main"), "discover_and_load_all_metrics")
@patch.object(import_module("heldtospec.cli.main"), "configure_logging")
@patch.object(import_module("heldtospec.cli.main"), "create_parser")
@patch.object(import_module("heldtospec.cli.main"), "load_configs_from_paths")
@patch.object(import_module("heldtospec.cli.main"), "DryRunExecutor")
def test_main_validate_fail(
    mock_executor_cls,
    mock_load,
    mock_create_parser,
    mock_configure_logging,
    mock_discover,
    mock_cleanup,
):
    mock_create_parser.return_value.parse_args.return_value = create_mock_args(
        config=["c.yaml"], validate_only=True
    )
    # Not a bare RootConfig(): a config with no analysis tasks is now
    # rejected up front (it would check nothing and report success), so an
    # empty one would make these tests pass without reaching DryRunExecutor.
    mock_load.return_value = _config_with_one_task()

    mock_plan = MagicMock()
    mock_plan.valid = False
    mock_plan.issues = [MagicMock(severity="error", message="bad", suggestion=None)]
    mock_plan.metric_count = 5

    mock_executor = mock_executor_cls.return_value
    mock_executor.create_plan.return_value = mock_plan

    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 1


# --- Added by the cli/main.py audit ---------------------------------------
#
# The top-level `except HeldToSpecError` called sys.exit(ExitCode.CONFIG_ERROR)
# for every heldtospec error, so a cancelled run, an expired timeout, a plugin
# failure and an unreadable file were all reported as "your config is broken".
# ExitCode.TIMEOUT_ERROR, ExitCode.CANCELLED and ExitCode.PLUGIN_ERROR were
# documented in the exit-code table and used nowhere in src/ - a grep for each
# returned zero hits - so no run could produce them.


class TestExitCodeMapping:
    @pytest.mark.parametrize(
        "error_factory,expected_name",
        [
            (
                lambda: __import__(
                    "heldtospec.errors", fromlist=["x"]
                ).OperationCancelledError(),
                "CANCELLED",
            ),
            (
                lambda: __import__(
                    "heldtospec.errors", fromlist=["x"]
                ).TimeoutExpiredError("t"),
                "TIMEOUT_ERROR",
            ),
            (
                lambda: __import__("heldtospec.errors", fromlist=["x"]).PluginError(
                    "p"
                ),
                "PLUGIN_ERROR",
            ),
            (
                lambda: __import__("heldtospec.errors", fromlist=["x"]).DataIngestError(
                    "d"
                ),
                "DATA_ERROR",
            ),
        ],
    )
    def test_specific_errors_get_their_own_code(self, error_factory, expected_name):
        from heldtospec.cli.main import _exit_code_for
        from heldtospec.errors import ExitCode

        assert _exit_code_for(error_factory()) == getattr(ExitCode, expected_name)

    def test_a_config_error_is_still_a_config_error(self):
        from heldtospec.cli.main import _exit_code_for
        from heldtospec.errors import ConfigError, ExitCode

        assert _exit_code_for(ConfigError("bad")) == ExitCode.CONFIG_ERROR

    def test_an_unmapped_error_keeps_the_previous_behaviour(self):
        """This change should only narrow wrong answers, never widen them."""
        from heldtospec.cli.main import _exit_code_for
        from heldtospec.errors import ExitCode, MetricError

        assert _exit_code_for(MetricError("boom")) == ExitCode.CONFIG_ERROR

    def test_subclasses_resolve_to_the_nearest_mapping(self):
        from heldtospec.cli.main import _exit_code_for
        from heldtospec.errors import ExitCode, S3Error

        # S3Error derives from RemoteSourceError -> DataIngestError
        assert _exit_code_for(S3Error("net")) == ExitCode.DATA_ERROR

    def test_the_documented_codes_are_now_reachable(self):
        """All three were dead constants before."""
        from heldtospec.cli.main import _ERROR_EXIT_CODES
        from heldtospec.errors import ExitCode

        reachable = {code for _, code in _ERROR_EXIT_CODES}
        for name in ("CANCELLED", "TIMEOUT_ERROR", "PLUGIN_ERROR"):
            assert getattr(ExitCode, name) in reachable, f"{name} still unreachable"


def test_version_metadata_is_not_hardcoded():
    """`heldtospec_version` was the literal "0.3.0" - the only such string in src/.

    It happened to match `__version__` at the time, so this was latent rather
    than live: it would have started reporting the wrong version at the next
    release.
    """
    import inspect

    import heldtospec
    from heldtospec.cli import runner as runner_mod

    source = inspect.getsource(runner_mod._build_public_result)
    assert f'"heldtospec_version": "{heldtospec.__version__}"' not in source, (
        "the version is hardcoded next to heldtospec_version"
    )
    assert '"heldtospec_version": __version__' in source
