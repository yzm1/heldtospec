"""Tests for the interactive CLI builder (quivra init)."""

import argparse
from unittest.mock import patch

import pytest

from quivra.cli.init import handle_init_command, register_init_commands


@pytest.fixture
def mock_args():
    return argparse.Namespace(
        output="quivra.yaml", non_interactive=False, template="basic"
    )


def test_register_init_commands():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers()
    register_init_commands(subparsers)
    assert "init" in subparsers.choices


@patch("quivra.cli.init.Confirm")
@patch("quivra.cli.init.Console")
def test_handle_init_interactive_abort_overwrite(mock_console, mock_confirm, tmp_path):
    output = tmp_path / "quivra.yaml"
    output.touch()
    args = argparse.Namespace(
        output=str(output), non_interactive=False, template="basic"
    )

    mock_confirm.ask.return_value = False

    result = handle_init_command(args)
    assert result == 0
    # Should print Aborted
    mock_console.return_value.print.assert_any_call("[dim]Aborted.[/dim]")


@patch("quivra.cli.init._generate_template")
def test_handle_init_non_interactive(mock_gen, tmp_path):
    output = tmp_path / "test.yaml"
    args = argparse.Namespace(
        output=str(output), non_interactive=True, template="minimal"
    )
    mock_gen.return_value = {"tasks": []}

    handle_init_command(args)

    assert output.exists()
    mock_gen.assert_called_with("minimal")


@patch("quivra.cli.init._interactive_wizard")
@patch("quivra.cli.init.Console")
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


@patch("quivra.cli.init._interactive_wizard")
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
# `quivra init` - the first command a new user runs - produced configs quivra
# refused to load. The templates and both wizards described a config language
# that does not exist: `sources` as a mapping rather than a list, a top-level
# `tasks` key instead of `validate`, source/metric/threshold instead of
# dataset/checks/thresholds, and metric names (null_ratio, distinct_ratio,
# column_count, mean) that are not in the registry.
#
#     sources: Input should be a valid list
#     tasks: unknown option 'tasks' (valid here: analysis_tasks, ...)
#
# It also told the user to run `quivra validate <file>`, which exits 2.

import yaml

from quivra.config import RootConfig

TEMPLATES = ["minimal", "basic", "comprehensive"]


class TestTemplatesAreLoadable:
    @pytest.mark.parametrize("template", TEMPLATES)
    def test_the_template_loads(self, template):
        """The whole point of a template: quivra must accept it."""
        from quivra.cli.init import _generate_template

        RootConfig.model_validate(_generate_template(template))

    @pytest.mark.parametrize("template", TEMPLATES)
    def test_template_metrics_are_registered(self, template):
        """`null_ratio`, `distinct_ratio` and `column_count` never existed."""
        from quivra.cli.init import _generate_template
        from quivra.metric_loader import discover_and_load_all_metrics
        from quivra.registry import get_all_metrics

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
        from quivra.cli.init import _format_config, _generate_template

        path = tmp_path / "c.yaml"
        path.write_text(_format_config(_generate_template(template)), encoding="utf-8")
        RootConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class TestWizardOutputIsLoadable:
    def test_a_table_task_builds_a_valid_config(self):
        from quivra.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "data/sample.csv"}},
            [{"name": "t", "source": "main", "metric": "row_count"}],
        )
        RootConfig.model_validate(cfg)
        assert cfg["validate"][0]["dataset"] == "main"
        assert cfg["validate"][0]["checks"] == ["row_count"]

    def test_a_column_task_uses_column_metrics(self):
        from quivra.cli.init import _build_config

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
        from quivra.cli.init import _build_config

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
        from quivra.cli.init import _build_config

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
        from quivra.cli.init import _build_config

        cfg = _build_config(
            {"main": {"path": "d.csv"}},
            [{"name": "t", "source": "main", "metric": "row_count"}],
            {"format": "json", "path": "r.json"},
        )
        RootConfig.model_validate(cfg)
        assert cfg["outputs"][0]["path"] == "r.json"


def test_next_steps_do_not_name_a_command_that_does_not_exist():
    """init told users to run `quivra validate <file>`, which exits 2."""
    import inspect

    from quivra.cli import init as init_mod

    source = inspect.getsource(init_mod)
    assert "quivra validate " not in source, (
        "init still tells the user to run `quivra validate`, which is not a subcommand"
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

    from quivra.cli.init import register_init_commands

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
