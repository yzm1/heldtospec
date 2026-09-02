"""`heldtospec <command> --help` must say what the command does.

Eight of the thirteen subcommands set only `help=`, which argparse shows in the
*parent's* listing. Their own `--help` was a bare usage block:

    usage: heldtospec doctor [-h] [-c CONFIG]

    options:
      -h, --help           show this help message and exit
      -c, --config CONFIG  Path to configuration file to validate.

Five did set `description=`, so this was an inconsistency rather than a
convention - which is the shape that goes unnoticed, because whoever writes the
next subcommand copies whichever neighbour they happen to open.

Derived from the parser rather than a list of names, so a subcommand added
later is covered without editing this file.
"""

import pytest

from heldtospec.cli.parser import create_parser


def _subcommands() -> dict:
    found = {}
    for action in create_parser()._actions:
        choices = getattr(action, "choices", None)
        if isinstance(choices, dict):
            found.update(choices)
    return found


SUBCOMMANDS = sorted(_subcommands())


def test_there_are_subcommands_to_check():
    """Guard: if the parser stops exposing them, every case below vanishes."""
    assert len(SUBCOMMANDS) >= 10


@pytest.mark.parametrize("name", SUBCOMMANDS)
def test_the_subcommand_has_a_description(name):
    description = (getattr(_subcommands()[name], "description", None) or "").strip()
    assert description, (
        f"`heldtospec {name} --help` shows no description; set description= on its "
        f"parser so the command explains itself where a user asks"
    )


@pytest.mark.parametrize("name", SUBCOMMANDS)
def test_the_description_says_more_than_the_one_line_help(name):
    """A description identical to `help=` adds nothing.

    `help=` is a listing entry - a few words. The description is where someone
    who has already chosen the command finds out how it behaves.
    """
    parser = _subcommands()[name]
    description = " ".join((parser.description or "").split())
    assert len(description) > 40, (
        f"`heldtospec {name} --help` describes itself in {len(description)} "
        f"characters: {description!r}"
    )
