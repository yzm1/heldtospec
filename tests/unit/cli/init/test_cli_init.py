"""Tests for the interactive CLI builder (quivra init)."""

import argparse
from pathlib import Path
from unittest.mock import MagicMock, patch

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
