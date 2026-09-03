#!/usr/bin/env python3
"""Generate the complete argparse command and option index in docs/CLI.md."""

from __future__ import annotations

import argparse
import contextlib
import sys
from pathlib import Path

from heldtospec.cli.parser import create_parser

START = "<!-- BEGIN GENERATED CLI INDEX -->"
END = "<!-- END GENERATED CLI INDEX -->"
REPOSITORY = Path(__file__).resolve().parents[1]
DESTINATION = REPOSITORY / "docs" / "CLI.md"


def _commands() -> list[tuple[tuple[str, ...], argparse.ArgumentParser]]:
    commands: list[tuple[tuple[str, ...], argparse.ArgumentParser]] = []
    pending = [((), create_parser())]
    while pending:
        path, parser = pending.pop(0)
        commands.append((path, parser))
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                pending.extend(
                    (path + (name,), child)
                    for name, child in sorted(action.choices.items())
                )
    return commands


def _label(action: argparse.Action) -> str:
    if action.option_strings:
        label = ", ".join(action.option_strings)
    else:
        label = action.metavar or action.dest

    takes_value = (
        bool(action.option_strings)
        and action.nargs != 0
        and not isinstance(
            action,
            (
                argparse._HelpAction,
                argparse._StoreConstAction,
                argparse._AppendConstAction,
            ),
        )
    )
    if takes_value:
        if action.choices:
            value = "{" + ",".join(str(choice) for choice in action.choices) + "}"
        else:
            value = str(action.metavar or action.dest).upper()
        label = f"{label} {value}"
    return label.replace("|", "\\|")


def _description(parser: argparse.ArgumentParser, action: argparse.Action) -> str:
    if action.help is argparse.SUPPRESS:
        return ""
    help_text = str(action.help or "")
    with contextlib.suppress(KeyError, TypeError, ValueError):
        help_text = parser._get_formatter()._expand_help(action)  # noqa: SLF001
    return " ".join(help_text.split()).replace("|", "\\|")


def render() -> str:
    lines = [
        START,
        "## Complete command and option index",
        "",
        "This section is generated from the argparse tree. Run",
        "`python scripts/generate_cli_reference.py` after changing a command.",
        "",
    ]
    for path, parser in _commands():
        actions = [
            action
            for action in parser._actions
            if not isinstance(action, argparse._SubParsersAction)
            and action.help is not argparse.SUPPRESS
        ]
        command = "heldtospec" + (" " + " ".join(path) if path else "")
        lines.extend(
            [
                f"### `{command}`",
                "",
                "| Argument or option | Description |",
                "|---|---|",
            ]
        )
        for action in actions:
            lines.append(f"| `{_label(action)}` | {_description(parser, action)} |")
        if not actions:
            lines.append("| — | No command-specific arguments. |")
        lines.append("")
    lines.extend([END, ""])
    return "\n".join(lines)


def update(*, check: bool = False) -> int:
    original = DESTINATION.read_text(encoding="utf-8")
    generated = render()
    if START in original and END in original:
        before, remainder = original.split(START, 1)
        _, after = remainder.split(END, 1)
        expected = before.rstrip() + "\n\n" + generated + after.lstrip("\n")
    else:
        expected = original.rstrip() + "\n\n" + generated

    if expected == original:
        return 0
    if check:
        print(
            "docs/CLI.md is stale; run python scripts/generate_cli_reference.py",
            file=sys.stderr,
        )
        return 1
    DESTINATION.write_text(expected, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(update(check="--check" in sys.argv[1:]))
