"""Tests for the interactive CLI builder (heldtospec init)."""

import argparse
from unittest.mock import patch

import pytest

from heldtospec.cli.init import handle_init_command, register_init_commands


@pytest.fixture
def mock_args():
    return argparse.Namespace(
        output="heldtospec.yaml", non_interactive=False, template="basic"
    )


def test_register_init_commands():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers()
    register_init_commands(subparsers)
    assert "init" in subparsers.choices


@patch("heldtospec.cli.init.Confirm")
@patch("heldtospec.cli.init.Console")
def test_handle_init_interactive_abort_overwrite(mock_console, mock_confirm, tmp_path):
    output = tmp_path / "heldtospec.yaml"
    output.touch()
    args = argparse.Namespace(
        output=str(output), non_interactive=False, template="basic"
    )

    mock_confirm.ask.return_value = False

    result = handle_init_command(args)
    assert result == 0
    # Should print Aborted
    mock_console.return_value.print.assert_any_call("[dim]Aborted.[/dim]")


@patch("heldtospec.cli.init._generate_template")
def test_handle_init_non_interactive(mock_gen, tmp_path):
    output = tmp_path / "test.yaml"
    args = argparse.Namespace(
        output=str(output), non_interactive=True, template="minimal"
    )
    mock_gen.return_value = {"tasks": []}

    handle_init_command(args)

    assert output.exists()
    mock_gen.assert_called_with("minimal")


@patch("heldtospec.cli.init._interactive_wizard")
@patch("heldtospec.cli.init.Console")
def test_handle_init_wizard_success(mock_console, mock_wizard, tmp_path):
    output = tmp_path / "wizard.yaml"
    args = argparse.Namespace(
        output=str(output), non_interactive=False, template="basic"
    )
    mock_wizard.return_value = {"tasks": []}

    handle_init_command(args)

    assert output.exists()
    mock_wizard.assert_called_once()
    mock_console.return_value.print.assert_any_call(
        f"\n[bold green]✓[/bold green] Config written to [cyan]{output}[/cyan]"
    )


@patch("heldtospec.cli.init._interactive_wizard")
def test_handle_init_wizard_cancel(mock_wizard, tmp_path):
    output = tmp_path / "wizard.yaml"
    args = argparse.Namespace(
        output=str(output), non_interactive=False, template="basic"
    )
    mock_wizard.return_value = None

    handle_init_command(args)

    assert not output.exists()
    mock_wizard.assert_called_once()


# --- Added by the cli/init.py audit ---------------------------------------
#
# `heldtospec init` - the first command a new user runs - produced configs heldtospec
# refused to load. The templates and both wizards described a config language
# that does not exist: `sources` as a mapping rather than a list, a top-level
# `tasks` key instead of `validate`, source/metric/threshold instead of
# dataset/checks/thresholds, and metric names (null_ratio, distinct_ratio,
# column_count, mean) that are not in the registry.
#
#     sources: Input should be a valid list
#     tasks: unknown option 'tasks' (valid here: analysis_tasks, ...)
#
# It also told the user to run `heldtospec validate <file>`, which exits 2.

import yaml

from heldtospec.config import RootConfig

TEMPLATES = ["minimal", "basic", "comprehensive"]


class TestTemplatesAreLoadable:
    @pytest.mark.parametrize("template", TEMPLATES)
    def test_the_template_loads(self, template):
        """The whole point of a template: heldtospec must accept it."""
        from heldtospec.cli.init import _generate_template

        RootConfig.model_validate(_generate_template(template))

    @pytest.mark.parametrize("template", TEMPLATES)
    def test_template_metrics_are_registered(self, template):
        """`null_ratio`, `distinct_ratio` and `column_count` never existed."""
        from heldtospec.cli.init import _generate_template
        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.registry import get_all_metrics

        discover_and_load_all_metrics()
        known = set(get_all_metrics())

        used: set[str] = set()
        for task in _generate_template(template)["validate"]:
            used.update(c for c in task.get("checks", []) if isinstance(c, str))
            for rule in task.get("column_metrics", []):
                used.update(m for m in rule["metrics"] if isinstance(m, str))
            used.update(task.get("thresholds", {}))

        unknown = sorted(used - known)
        assert not unknown, f"{template} template uses unregistered metrics: {unknown}"

    @pytest.mark.parametrize("template", TEMPLATES)
    def test_the_written_file_round_trips(self, template, tmp_path):
        from heldtospec.cli.init import _format_config, _generate_template

        path = tmp_path / "c.yaml"
        path.write_text(_format_config(_generate_template(template)), encoding="utf-8")
        RootConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class TestWizardOutputIsLoadable:
    def test_a_table_task_builds_a_valid_config(self):
        from heldtospec.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "data/sample.csv"}},
            [{"name": "t", "source": "main", "metric": "row_count"}],
        )
        RootConfig.model_validate(cfg)
        assert cfg["validate"][0]["dataset"] == "main"
        assert cfg["validate"][0]["checks"] == ["row_count"]

    def test_a_column_task_uses_column_metrics(self):
        from heldtospec.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "d.csv"}},
            [
                {
                    "name": "t",
                    "source": "main",
                    "metric": "column_null_percentage",
                    "column": "id",
                }
            ],
        )
        RootConfig.model_validate(cfg)
        rule = cfg["validate"][0]["column_metrics"][0]
        assert rule["cols"] == ["id"]

    @pytest.mark.parametrize(
        "operator,field", [(">=", "min"), ("<=", "max"), ("==", "eq")]
    )
    def test_thresholds_map_to_rule_fields(self, operator, field):
        from heldtospec.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "d.csv"}},
            [
                {
                    "name": "t",
                    "source": "main",
                    "metric": "row_count",
                    "threshold": {operator: 5},
                }
            ],
        )
        RootConfig.model_validate(cfg)
        assert cfg["validate"][0]["thresholds"]["row_count"] == {field: 5}

    def test_an_inexpressible_operator_is_dropped_not_emitted(self):
        """`>` has no ThresholdRule equivalent; emitting it would not load."""
        from heldtospec.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "d.csv"}},
            [
                {
                    "name": "t",
                    "source": "main",
                    "metric": "row_count",
                    "threshold": {">": 5},
                }
            ],
        )
        RootConfig.model_validate(cfg)
        assert "thresholds" not in cfg["validate"][0]

    def test_output_config_becomes_outputs(self):
        from heldtospec.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "d.csv"}},
            [{"name": "t", "source": "main", "metric": "row_count"}],
            {"format": "json", "path": "r.json"},
        )
        RootConfig.model_validate(cfg)
        assert cfg["outputs"][0]["path"] == "r.json"


def test_next_steps_do_not_name_a_command_that_does_not_exist():
    """init told users to run `heldtospec validate <file>`, which exits 2."""
    import inspect

    from heldtospec.cli import init as init_mod

    source = inspect.getsource(init_mod)
    assert "heldtospec validate " not in source, (
        "init still tells the user to run `heldtospec validate`, which is not a subcommand"
    )


def test_the_template_list_matches_what_the_cli_accepts():
    """`TEMPLATES` is written out by hand; `--template`'s `choices` is what the
    CLI actually accepts. A template added to the parser but not here would go
    untested, and one removed from the parser would leave a test exercising a
    value users can no longer pass.

    Derived and compared rather than parametrised over the parser directly: if
    the traversal below ever returns nothing, this fails saying so, whereas a
    parametrize over an empty list would silently collect no tests at all.
    """
    import argparse

    from heldtospec.cli.init import register_init_commands

    parser = argparse.ArgumentParser()
    register_init_commands(parser.add_subparsers(dest="command"))

    init_parser = parser._subparsers._group_actions[0].choices["init"]
    choices = next(
        (
            action.choices
            for action in init_parser._actions
            if "--template" in getattr(action, "option_strings", [])
        ),
        None,
    )
    assert choices, (
        "could not read --template choices from the init parser; argparse "
        "internals may have changed and this guard is no longer looking at "
        "anything"
    )
    assert set(choices) == set(TEMPLATES), {
        "accepted but untested": sorted(set(choices) - set(TEMPLATES)),
        "tested but not accepted": sorted(set(TEMPLATES) - set(choices)),
    }


# `handle_init_command`'s three exception handlers were reached by no test.
# Each maps a way the wizard can end to a documented exit code, and an exit
# code is the whole interface a CI job sees -- a wrong one here means a
# pipeline that treats "the user pressed Ctrl-C" as "the config is broken", or
# worse, as success.
#
# The rest of `init.py`'s uncovered branches are the two prompt loops, which
# are covered by mocking every prompt in order. That tests the mock's script
# rather than the code, so it is deliberately not done here.


class TestTheWizardEndingEarlyMapsToTheRightExitCode:
    @pytest.mark.parametrize(
        ("raised", "expected", "why"),
        [
            ("_NoTerminal", 1, "stdin is not a terminal"),
            ("EOFError", 1, "input ended part-way through"),
            ("KeyboardInterrupt", 9, "the user interrupted"),
        ],
    )
    def test_the_exit_code(self, raised, expected, why, tmp_path, capsys):
        from heldtospec.cli import init as init_module

        exception = {
            "_NoTerminal": init_module._NoTerminal(),
            "EOFError": EOFError(),
            "KeyboardInterrupt": KeyboardInterrupt(),
        }[raised]
        target = tmp_path / "heldtospec.yaml"
        args = argparse.Namespace(
            output=str(target), non_interactive=False, template="basic"
        )

        with patch.object(init_module, "_interactive_wizard", side_effect=exception):
            code = handle_init_command(args)

        assert code == expected, f"{why} should exit {expected}"
        # Nothing partial is left behind for the next run to trip over.
        assert not target.exists()

    def test_no_terminal_says_what_to_run_instead(self, tmp_path, capsys):
        """The message is the whole value of catching this separately.

        Without it the user sees a traceback from deep inside a prompt library
        and has no way to know `--non-interactive` exists.
        """
        from heldtospec.cli import init as init_module

        args = argparse.Namespace(
            output=str(tmp_path / "c.yaml"), non_interactive=False, template="basic"
        )

        with patch.object(
            init_module, "_interactive_wizard", side_effect=init_module._NoTerminal()
        ):
            handle_init_command(args)

        stderr = capsys.readouterr().err
        assert "--non-interactive" in stderr
        assert "terminal" in stderr


class TestTheOverwritePromptWithoutRich:
    """`HAS_RICH` false falls back to `input()`, and that path was untested.

    It is the branch that runs where `rich` is not installed, which is exactly
    where a mistake is least likely to be noticed by the people developing.
    """

    @pytest.mark.parametrize("answer", ["n", "no", "", "anything else"])
    def test_declining_leaves_the_file_alone(self, answer, tmp_path):
        from heldtospec.cli import init as init_module

        target = tmp_path / "heldtospec.yaml"
        target.write_text("ORIGINAL\n")
        args = argparse.Namespace(
            output=str(target), non_interactive=True, template="basic"
        )

        with patch.object(init_module, "HAS_RICH", False):
            with patch("builtins.input", return_value=answer):
                code = handle_init_command(args)

        assert code == 0
        assert target.read_text() == "ORIGINAL\n"

    @pytest.mark.parametrize("answer", ["y", "Y", "yes", "YES"])
    def test_accepting_overwrites(self, answer, tmp_path):
        from heldtospec.cli import init as init_module

        target = tmp_path / "heldtospec.yaml"
        target.write_text("ORIGINAL\n")
        args = argparse.Namespace(
            output=str(target), non_interactive=True, template="basic"
        )

        with patch.object(init_module, "HAS_RICH", False):
            with patch("builtins.input", return_value=answer):
                code = handle_init_command(args)

        assert code == 0
        assert target.read_text() != "ORIGINAL\n"
        assert "sources" in target.read_text()


def test_the_success_message_without_rich_still_names_the_next_command(
    tmp_path, capsys
):
    from heldtospec.cli import init as init_module

    target = tmp_path / "heldtospec.yaml"
    args = argparse.Namespace(
        output=str(target), non_interactive=True, template="basic"
    )

    with patch.object(init_module, "HAS_RICH", False):
        code = handle_init_command(args)

    out = capsys.readouterr().out
    assert code == 0
    assert f"heldtospec -c {target}" in out
