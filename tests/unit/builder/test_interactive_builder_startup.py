"""The builder's startup path: loading an existing config, or declining to.

`builder/interactive.py` sits at 44.2% of branches, and almost all of that is
`run_interactive_builder`'s main menu -- a 130-line `questionary` loop. Cover-
ing it means scripting an answer for every prompt in order, which asserts that
the mock returns what the mock was told to return. That is deliberately not
done here; the number would move and nothing would be safer.

What *is* worth holding is the startup block before the menu, because it has
three outcomes that are real behaviour rather than prompt plumbing:

  * cancelling the load prompt must leave without starting the wizard;
  * declining the load must start from an empty config, not from a partial
    read of the file;
  * a config that does not parse must not end the session. Someone reaching
    for the builder to *fix* a broken config is the likeliest person to have
    one, and a wizard that dies on the file it was opened to repair is
    useless exactly when it is needed.
"""

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from heldtospec.builder import interactive as builder


def _answers(*values):
    """A questionary factory whose prompts answer `values` in order."""
    remaining = iter(values)

    def factory(*args, **kwargs):
        prompt = MagicMock()
        prompt.ask.return_value = next(remaining)
        return prompt

    return factory


@pytest.fixture
def config_file(tmp_path: Path) -> Path:
    target = tmp_path / "heldtospec.yaml"
    target.write_text("data_sources: []\nanalysis_tasks: []\n")
    return target


def test_cancelling_the_load_prompt_leaves_without_starting(config_file):
    """`None` from questionary is a cancel, and is not the same as `False`."""
    with (
        patch.object(builder.questionary, "confirm", side_effect=_answers(None)),
        patch.object(builder.questionary, "select") as select,
    ):
        builder.run_interactive_builder(config_file)

    assert not select.called, "cancelling the load prompt still opened the main menu"


def test_declining_the_load_still_opens_the_menu(config_file):
    with (
        patch.object(builder.questionary, "confirm", side_effect=_answers(False, True)),
        patch.object(builder.questionary, "select", side_effect=_answers(None)) as sel,
    ):
        builder.run_interactive_builder(config_file)

    assert sel.called


def test_a_config_that_does_not_validate_does_not_end_the_session(tmp_path, capsys):
    broken = tmp_path / "broken.yaml"
    broken.write_text("data_sources: [ {not: valid} ]\n")

    with (
        patch.object(builder.questionary, "confirm", side_effect=_answers(True, True)),
        patch.object(builder.questionary, "select", side_effect=_answers(None)) as sel,
    ):
        builder.run_interactive_builder(broken)

    assert sel.called, "a broken config ended the session instead of reporting it"


def test_an_absent_file_skips_the_load_prompt_entirely(tmp_path):
    """Nothing to load, so nothing to ask about."""
    with (
        patch.object(builder.questionary, "confirm") as confirm,
        patch.object(builder.questionary, "select", side_effect=_answers(None)),
    ):
        builder.run_interactive_builder(tmp_path / "does_not_exist.yaml")

    # The only `confirm` that may fire is the exit confirmation from the menu,
    # never a load prompt for a file that is not there.
    for call in confirm.call_args_list:
        assert "Load existing" not in str(call)


def test_inspect_file_schema_delegates_to_the_shared_implementation(tmp_path):
    """This module re-exports it; the wrapper must not drift into a second copy."""
    source = tmp_path / "a.csv"
    source.write_text("id,name\n1,ada\n")

    assert builder.inspect_file_schema(str(source)) == ["id", "name"]
