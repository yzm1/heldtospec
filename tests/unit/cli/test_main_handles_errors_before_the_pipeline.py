"""No CLI path may exit with a raw Python traceback.

`main()` had no handler of its own. The `HeldToSpecError` handler lives inside
`_run_pipeline_command`, and `_load_root_config` has its own, so config faults
looked clean -- but everything between them was unprotected. Plugin discovery
runs in `_handle_pre_execution_actions`, before the pipeline, so a third-party
plugin that failed the compatibility check raised PluginCompatibilityError
straight out of `main()`: the user saw a raw traceback and got exit 1, not the
PLUGIN_ERROR (7) the exception is already mapped to.

Verified against real installed plugins before this was written. A plugin
whose distribution declares no HeldToSpec dependency, and a compatible one that
raises on import, both exited 1 with a traceback; both now exit 7 with the
message naming the plugin, its distribution and the underlying error.
"""

import importlib

import pytest

from heldtospec.errors import (
    ConfigError,
    DataIngestError,
    ExitCode,
    OperationCancelledError,
    PluginCompatibilityError,
    PluginError,
)

main_mod = importlib.import_module("heldtospec.cli.main")


@pytest.fixture
def _quiet_startup(monkeypatch):
    """Reach `_handle_pre_execution_actions` without doing real work."""
    monkeypatch.setattr(main_mod, "handle_completion_commands", lambda args: None)
    monkeypatch.setattr(main_mod, "_configure_cli_environment", lambda args: False)
    monkeypatch.setattr(main_mod, "_dispatch_subcommand", lambda args: None)
    monkeypatch.setattr(main_mod, "_configure_file_cache", lambda args: None)
    monkeypatch.setattr(main_mod, "_load_root_config", lambda args, parser: object())
    monkeypatch.setattr(main_mod, "_apply_config_logging", lambda *a, **k: None)
    monkeypatch.setattr(
        main_mod, "_reject_empty_validation_config", lambda args, config: None
    )
    monkeypatch.setattr(main_mod, "_run_pipeline_command", lambda args, config: None)
    monkeypatch.setattr("sys.argv", ["heldtospec", "--config", "x.yaml"])


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (
            PluginCompatibilityError("bad plugin", plugin_name="p", entry_point="g:v"),
            ExitCode.PLUGIN_ERROR,
        ),
        (PluginError("plugin broke"), ExitCode.PLUGIN_ERROR),
        (DataIngestError("no data"), ExitCode.DATA_ERROR),
        (OperationCancelledError("stopped"), ExitCode.CANCELLED),
        (ConfigError("bad config"), ExitCode.CONFIG_ERROR),
    ],
)
def test_a_heldtospec_error_before_the_pipeline_gets_its_mapped_exit_code(
    _quiet_startup, monkeypatch, error, expected
):
    def explode(args, config):
        raise error

    monkeypatch.setattr(main_mod, "_handle_pre_execution_actions", explode)

    with pytest.raises(SystemExit) as exit_info:
        main_mod.main()

    assert exit_info.value.code == expected


def test_an_unexpected_error_before_the_pipeline_is_exit_5(_quiet_startup, monkeypatch):
    """A genuine bug still reports as one, rather than as a traceback."""

    def explode(args, config):
        raise RuntimeError("something nobody anticipated")

    monkeypatch.setattr(main_mod, "_handle_pre_execution_actions", explode)

    with pytest.raises(SystemExit) as exit_info:
        main_mod.main()

    assert exit_info.value.code == ExitCode.UNEXPECTED_ERROR


def test_a_normal_exit_passes_through_untouched(_quiet_startup, monkeypatch):
    """Guard: SystemExit is a BaseException, so the handler must not catch it.

    If it did, every successful run and every inner `sys.exit` would be
    rewritten to an error code by the wrapper meant to protect them.
    """

    def finish(args, config):
        raise SystemExit(ExitCode.THRESHOLD_VIOLATION)

    monkeypatch.setattr(main_mod, "_handle_pre_execution_actions", finish)

    with pytest.raises(SystemExit) as exit_info:
        main_mod.main()

    assert exit_info.value.code == ExitCode.THRESHOLD_VIOLATION
