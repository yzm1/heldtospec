"""Behavioral contracts for the CLI orchestration helpers.

These helpers own process effects and exit-code translation.  Exercising them
directly keeps the tests fast while still pinning the behavior that callers
observe through ``heldtospec``.
"""

from __future__ import annotations

import argparse
import importlib
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.cli.parser import create_parser
from heldtospec.config import AnalysisTask, DataSourceDefinition, FileSource, RootConfig
from heldtospec.errors import DataIngestError, ExitCode
from heldtospec.validation.codes import ValidationErrorCode
from heldtospec.validation.models import ValidationIssue

main_mod = importlib.import_module("heldtospec.cli.main")


def cli_args(**overrides):
    values = {
        "build_config": False,
        "command": None,
        "compare_to_baseline": False,
        "completion_shell": None,
        "config": None,
        "db_path": ".heldtospec/history.db",
        "degradation_mode": "allow_partial",
        "explain": False,
        "explain_optimized": False,
        "format": "markdown",
        "health_port": None,
        "install_completion": False,
        "list_metrics": False,
        "log_format": "text",
        "log_level": None,
        "migrate_config": None,
        "no_batch_metrics": False,
        "no_cache": False,
        "out": None,
        "parallel": False,
        "plan": False,
        "profile_execution": False,
        "polars_threads": None,
        "profile_timing": False,
        "progress": False,
        "quiet": False,
        "redact_secrets": True,
        "retry_attempts": None,
        "retry_delay": None,
        "schema_cache_path": None,
        "sample": False,
        "sample_seed": 42,
        "sample_size": 1000,
        "sample_strategy": "head",
        "stratify_col": None,
        "show_completion": False,
        "show_resolved": False,
        "store_results": False,
        "stream": None,
        "streaming": False,
        "timeout": None,
        "validate_config_only": False,
        "validate_only": False,
        "verbose": 0,
        "workers": 1,
        "baseline_runs": 5,
        "baseline_tolerance": None,
    }
    values.update(overrides)
    return argparse.Namespace(**values)


def one_task_config() -> RootConfig:
    return RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="source", files=[FileSource(alias="main", path="data.csv")]
            )
        ],
        analysis_tasks=[
            AnalysisTask(
                name="task",
                data_source_name="source",
                scope="table",
                default_metrics=["row_count"],
            )
        ],
    )


#: Handlers live in `cli.contract`, which owns the one dispatch table. This
#: module used to carry a second copy of the same branches, so an option added
#: in `contract.py` changed nothing at the command line -- the copy here is what
#: ran, and it did not know the option existed. These tests patch where the
#: handlers actually are, and would fail again if the duplicate came back.
contract_mod = importlib.import_module("heldtospec.cli.contract")


@pytest.mark.parametrize(
    ("contract_command", "target", "attributes"),
    [
        ("lint", "lint_contract", {"path": Path("contract.yaml")}),
        (
            "verify",
            "verify_contract",
            {
                "contract_path": Path("contract.yaml"),
                "data_path": Path("data.csv"),
                "reference": [],
                "strict": False,
            },
        ),
        (
            "prove",
            "prove_contract_cli",
            {
                "contract_path": Path("contract.yaml"),
                "register": Path("soundness.json"),
                "reference": [],
                "check": False,
            },
        ),
        (
            "docs",
            "generate_contract_docs",
            {"contract_path": Path("contract.yaml"), "output": Path("docs.md")},
        ),
    ],
)
def test_contract_subcommands_return_their_handler_exit_code(
    contract_command, target, attributes
):
    args = cli_args(command="contract", contract_command=contract_command, **attributes)
    with patch.object(contract_mod, target, return_value=7) as handler:
        with pytest.raises(SystemExit, match="7"):
            main_mod._dispatch_subcommand(args)
    handler.assert_called_once()


def test_contract_verify_discovers_metrics_before_validation():
    """The registry is empty until something fills it, and `verify` is the only
    contract subcommand that runs metrics. Loading it late enough that `lint`
    and `docs` keep working without it, but before validation, is the whole
    ordering constraint."""
    args = cli_args(
        command="contract",
        contract_command="verify",
        contract_path=Path("contract.yaml"),
        data_path=Path("data.csv"),
        reference=[],
        strict=False,
    )
    with (
        patch.object(contract_mod, "discover_and_load_all_metrics") as discover,
        patch.object(contract_mod, "verify_contract", return_value=0),
        pytest.raises(SystemExit, match="0"),
    ):
        main_mod._dispatch_subcommand(args)
    discover.assert_called_once_with()


@pytest.mark.parametrize("contract_command", ["lint", "docs"])
def test_the_subcommands_that_need_no_metrics_do_not_load_them(contract_command):
    """Loading the whole metric registry costs seconds. `lint` reads a YAML file
    and `docs` renders it; neither runs a metric, and paying for the registry to
    tell someone their contract has a typo is a tax on the fastest path."""
    args = cli_args(
        command="contract",
        contract_command=contract_command,
        path=Path("contract.yaml"),
        contract_path=Path("contract.yaml"),
        output=None,
    )
    target = "lint_contract" if contract_command == "lint" else "generate_contract_docs"
    with (
        patch.object(contract_mod, "discover_and_load_all_metrics") as discover,
        patch.object(contract_mod, target, return_value=0),
        pytest.raises(SystemExit, match="0"),
    ):
        main_mod._dispatch_subcommand(args)
    discover.assert_not_called()


def test_contract_init_delegates_to_the_initializer():
    args = cli_args(command="contract", contract_command="init")
    with (
        patch.object(contract_mod, "handle_contract_init", return_value=4) as handler,
        pytest.raises(SystemExit, match="4"),
    ):
        main_mod._dispatch_subcommand(args)
    handler.assert_called_once_with(args)


@pytest.mark.parametrize("watch_command", ["learn", "status"])
def test_watch_terminal_subcommands_propagate_exit_codes(watch_command):
    args = cli_args(command="watch", watch_command=watch_command)
    target = "learn_baselines" if watch_command == "learn" else "show_status"
    with (
        patch(f"heldtospec.cli.watch.{target}", return_value=3) as handler,
        pytest.raises(SystemExit, match="3"),
    ):
        main_mod._dispatch_subcommand(args)
    handler.assert_called_once_with(args)


def test_watch_run_returns_after_starting_detection():
    args = cli_args(command="watch", watch_command="run")
    with patch("heldtospec.cli.watch.run_detection") as run_detection:
        assert main_mod._dispatch_subcommand(args) is None
    run_detection.assert_called_once_with(args)


@pytest.mark.parametrize(
    ("command", "target"),
    [
        ("lineage", "handle_lineage_command"),
        ("generate", "handle_generate_command"),
        ("diff", "handle_diff_command"),
        ("profile", "handle_profile_command"),
        ("infer", "handle_infer_command"),
        ("init", "handle_init_command"),
    ],
)
def test_regular_subcommands_propagate_exit_codes(command, target):
    args = cli_args(command=command)
    with (
        patch.object(main_mod, target, return_value=2) as handler,
        pytest.raises(SystemExit, match="2"),
    ):
        main_mod._dispatch_subcommand(args)
    handler.assert_called_once_with(args)


def test_doctor_normalizes_a_list_config_path():
    args = cli_args(command="doctor", config=[Path("config.yaml")])
    with (
        patch("heldtospec.cli.doctor.run_doctor", return_value=0) as doctor,
        pytest.raises(SystemExit, match="0"),
    ):
        main_mod._dispatch_subcommand(args)
    doctor.assert_called_once_with(config_path="config.yaml", quiet=False)


def test_parser_supplied_handler_and_legacy_migration_are_dispatched():
    handler = MagicMock(return_value=6)
    args = cli_args(func=handler)
    with pytest.raises(SystemExit, match="6"):
        main_mod._dispatch_subcommand(args)
    handler.assert_called_once_with(args)

    args = cli_args(migrate_config=Path("old.yaml"), validate_only=True)
    with (
        patch("heldtospec.cli.migrate.migrate_config", return_value=0) as migrate,
        pytest.raises(SystemExit, match="0"),
    ):
        main_mod._dispatch_subcommand(args)
    migrate.assert_called_once_with(Path("old.yaml"), dry_run=True)


def test_empty_runtime_config_is_rejected_with_specific_context():
    args = cli_args(config=[Path("config.yaml")])
    with (
        patch.object(main_mod, "print_error") as print_error,
        pytest.raises(SystemExit) as raised,
    ):
        main_mod._reject_empty_validation_config(args, RootConfig())
    assert raised.value.code == ExitCode.CONFIG_ERROR
    assert "defines no" in str(print_error.call_args.args[0])

    config = RootConfig(
        data_sources=[
            DataSourceDefinition(
                name="source", files=[FileSource(alias="main", path="data.csv")]
            )
        ]
    )
    with (
        patch.object(main_mod, "print_error") as print_error,
        pytest.raises(SystemExit),
    ):
        main_mod._reject_empty_validation_config(args, config)
    assert "defines data sources" in str(print_error.call_args.args[0])


def test_config_only_validation_reports_success_and_failures(monkeypatch, capsys):
    config = one_task_config()
    args = cli_args(validate_config_only=True)

    monkeypatch.setattr(main_mod, "discover_and_load_all_metrics", MagicMock())
    # Discovery is mocked, so planning would see whatever registry an earlier
    # test left behind: alone, this failed on "Metric 'row_count' not found".
    with (
        patch("heldtospec.validator.validate_analysis_task"),
        patch("heldtospec.planning.build_execution_plan"),
    ):
        with pytest.raises(SystemExit, match="0"):
            main_mod._handle_validate_config_only(args, config)
    assert "Data files were not read" in capsys.readouterr().out

    issue = ValidationIssue(
        code=ValidationErrorCode.UNKNOWN_METRIC,
        message="unknown metric",
        suggestion="register it",
    )

    def add_issue(_task, _cache, _datasets, issues, *, data_inspected=True):
        issues.append(issue)

    with patch("heldtospec.validator.validate_analysis_task", side_effect=add_issue):
        with pytest.raises(SystemExit) as raised:
            main_mod._handle_validate_config_only(args, config)
    assert raised.value.code == ExitCode.CONFIG_ERROR
    output = capsys.readouterr().out
    assert "unknown metric" in output
    assert "register it" in output


def test_dry_run_writes_structured_output_and_explains_markdown_issues(
    tmp_path, capsys
):
    config = one_task_config()
    plan = SimpleNamespace(valid=True, issues=[], metric_count=1)
    destination = tmp_path / "plan.yaml"
    with patch.object(main_mod, "DryRunExecutor") as executor:
        executor.return_value.create_plan.return_value = plan
        with pytest.raises(SystemExit, match="0"):
            main_mod._handle_dry_run(
                cli_args(validate_only=True, format="yaml", out=destination), config
            )
    assert "status: passed" in destination.read_text(encoding="utf-8")

    issue = ValidationIssue(
        code=ValidationErrorCode.UNKNOWN_METRIC,
        message="unknown metric",
        suggestion="register it",
    )
    plan = SimpleNamespace(valid=False, issues=[issue], metric_count=0)
    with (
        patch.object(main_mod, "DryRunExecutor") as executor,
        patch.object(main_mod, "print_execution_plan") as print_plan,
    ):
        executor.return_value.create_plan.return_value = plan
        with pytest.raises(SystemExit, match="1"):
            main_mod._handle_dry_run(cli_args(plan=True), config)
    print_plan.assert_called_once_with(plan)
    output = capsys.readouterr().out
    assert "unknown metric" in output
    assert "register it" in output


def test_builder_unavailable_fails_instead_of_claiming_success(monkeypatch, capsys):
    monkeypatch.setattr(main_mod, "BUILDER_AVAILABLE", False)
    with pytest.raises(SystemExit, match="1"):
        main_mod._handle_builder(cli_args(build_config=True))
    assert "not yet implemented" in capsys.readouterr().err


def test_parallel_executor_uses_spawn_and_balances_threads(monkeypatch):
    monkeypatch.delenv("POLARS_MAX_THREADS", raising=False)
    pool = MagicMock()
    with (
        patch.object(main_mod.multiprocessing, "cpu_count", return_value=8),
        patch.object(
            main_mod.multiprocessing, "get_context", return_value="spawn"
        ) as context,
        patch.object(main_mod, "ProcessPoolExecutor", return_value=pool) as pool_type,
    ):
        assert (
            main_mod._create_parallel_executor(cli_args(parallel=True), RootConfig())
            is pool
        )
    context.assert_called_once_with("spawn")
    assert pool_type.call_args.kwargs["max_workers"] == 8
    assert (
        pool_type.call_args.kwargs["initializer"]
        is main_mod._initialize_parallel_worker
    )
    assert main_mod.os.environ["POLARS_MAX_THREADS"] == "1"


def test_parallel_executor_respects_worker_and_thread_overrides(monkeypatch):
    pool = MagicMock()
    with patch.object(main_mod, "ProcessPoolExecutor", return_value=pool) as pool_type:
        assert (
            main_mod._create_parallel_executor(
                cli_args(workers=3, polars_threads=2), RootConfig()
            )
            is pool
        )
    assert pool_type.call_args.kwargs["max_workers"] == 3
    assert main_mod.os.environ["POLARS_MAX_THREADS"] == "2"


def test_health_server_is_optional_and_startup_failure_is_nonfatal():
    config = RootConfig()
    assert main_mod._start_health_server(cli_args(), config) is None

    server = MagicMock()
    with patch.object(main_mod, "HealthServer", return_value=server) as server_type:
        assert (
            main_mod._start_health_server(cli_args(health_port=9090), config) is server
        )
    server_type.assert_called_once_with(host=config.runtime.health.host, port=9090)
    server.start.assert_called_once_with()

    with patch.object(main_mod, "HealthServer", side_effect=OSError("busy")):
        assert main_mod._start_health_server(cli_args(health_port=9090), config) is None


def test_retry_sampling_and_action_options_are_translated():
    assert main_mod._retry_policy_from_args(cli_args()) is None
    policy = main_mod._retry_policy_from_args(cli_args(retry_delay=0.25))
    assert policy is not None
    assert policy.max_attempts == 3
    assert policy.initial_delay == 0.25

    assert main_mod._sampling_config_from_args(cli_args()) is None
    sampling = main_mod._sampling_config_from_args(
        cli_args(sample=True, sample_strategy="random", sample_size=25, sample_seed=7)
    )
    assert sampling is not None
    assert sampling.size == 25
    assert sampling.seed == 7

    config = RootConfig()
    assert main_mod._result_actions(cli_args(validate_only=True), config) == ()
    assert main_mod._result_actions(cli_args(stream=Path("rows.jsonl")), config) == ()
    with patch.object(main_mod, "_build_cli_output_action", return_value="cli"):
        assert main_mod._result_actions(cli_args(), config) == ("cli",)


def test_invoke_pipeline_normalizes_legacy_and_public_results():
    args = cli_args()
    config = RootConfig()
    token = MagicMock()
    public = ValidationResult.from_pipeline(pl.DataFrame(), ExitCode.SUCCESS)

    with (
        patch.object(main_mod, "_result_actions", return_value=()),
        patch.object(main_mod, "run_pipeline", return_value=public),
    ):
        result, code = main_mod._invoke_pipeline(args, config, token, None, None)
    assert result is public
    assert code == ExitCode.SUCCESS

    records = pl.DataFrame({"metric": ["row_count"], "value": [1]})
    with (
        patch.object(main_mod, "_result_actions", return_value=()) as actions,
        patch.object(
            main_mod,
            "run_pipeline",
            return_value=(records, ExitCode.METRIC_ERROR, []),
        ),
        patch.object(main_mod, "execute_result_actions") as execute_actions,
    ):
        result, code = main_mod._invoke_pipeline(args, config, token, None, None)
    assert result.results.equals(records)
    assert code == ExitCode.METRIC_ERROR
    execute_actions.assert_called_once_with(result, actions.return_value)


def test_invoke_pipeline_stops_progress_even_when_execution_fails():
    args = cli_args(progress=True)
    progress = MagicMock()
    with (
        patch.object(main_mod, "Progress", return_value=progress),
        patch.object(main_mod, "RichProgressAdapter") as adapter,
        patch.object(main_mod, "_result_actions", return_value=()),
        patch.object(main_mod, "run_pipeline", side_effect=RuntimeError("boom")),
        pytest.raises(RuntimeError, match="boom"),
    ):
        main_mod._invoke_pipeline(args, RootConfig(), MagicMock(), None, None)
    progress.start.assert_called_once_with()
    progress.stop.assert_called_once_with()
    assert adapter.called


@pytest.mark.parametrize(
    ("args", "result_code", "expected"),
    [
        (cli_args(validate_only=True), ExitCode.SUCCESS, ExitCode.SUCCESS),
        (cli_args(stream=Path("rows.jsonl")), ExitCode.DATA_ERROR, ExitCode.DATA_ERROR),
        (cli_args(), ExitCode.METRIC_ERROR, ExitCode.METRIC_ERROR),
        (
            cli_args(),
            ExitCode.THRESHOLD_VIOLATION,
            ExitCode.THRESHOLD_VIOLATION,
        ),
    ],
)
def test_exit_after_pipeline_preserves_semantic_exit_codes(args, result_code, expected):
    result = ValidationResult.from_pipeline(pl.DataFrame(), result_code)
    with pytest.raises(SystemExit) as raised:
        main_mod._exit_after_pipeline(args, result, result_code)
    assert raised.value.code == expected


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (DataIngestError("missing"), ExitCode.DATA_ERROR),
        (RuntimeError("bug"), ExitCode.UNEXPECTED_ERROR),
    ],
)
def test_pipeline_command_translates_failures_and_closes_resources(failure, expected):
    args = cli_args(timeout=0.01)
    executor = MagicMock()
    health_server = MagicMock()
    signal_handler = MagicMock()
    signal_handler.__enter__.return_value = SimpleNamespace(token=MagicMock())
    cleanup_scope = MagicMock(return_value=nullcontext())

    with (
        patch.object(main_mod, "SignalHandler", return_value=signal_handler),
        patch.object(main_mod, "TimeoutContext", return_value=nullcontext()),
        patch.object(main_mod, "_create_parallel_executor", return_value=executor),
        patch.object(main_mod, "_start_health_server", return_value=health_server),
        patch.object(main_mod.cleanup_registry, "cleanup_scope", cleanup_scope),
        patch.object(main_mod, "_invoke_pipeline", side_effect=failure),
        patch.object(main_mod, "print_error"),
        patch.object(main_mod, "_warn_about_stale_outputs") as warn_stale,
        pytest.raises(SystemExit) as raised,
    ):
        main_mod._run_pipeline_command(args, RootConfig())
    assert raised.value.code == expected
    executor.shutdown.assert_called_once_with(wait=False, cancel_futures=True)
    health_server.stop.assert_called_once_with()
    assert warn_stale.called is isinstance(failure, DataIngestError)


def test_cli_args_fixture_covers_every_parser_destination():
    """`cli_args()` must supply every attribute the real parser produces.

    The fixture hand-maintains its defaults, so it drifts silently: a new
    flag lands in the parser, `cli_args()` keeps returning a Namespace
    without it, and any helper reading that attribute raises AttributeError
    in tests while working fine in production. When `--stratify-col` was
    added the fixture was already missing six other destinations.

    Values are deliberately not compared -- four of the fixture's defaults
    differ from the parser's on purpose.
    """
    parser = create_parser()
    produced = {
        action.dest
        for action in parser._actions
        if action.default is not argparse.SUPPRESS
    } - {"help", "command"}
    assert produced - set(vars(cli_args())) == set()
