"""The parser's promises must match the parser.

Three `--help` strings stated defaults the parser did not have::

    --format          help says default='markdown'  actual='table'
    --retry-attempts  help says default='3'         actual=None
    --retry-delay     help says default='1'         actual=None

The `--format` one was self-inflicted: Finding 102 changed the parser default
without updating HELP_FORMAT. The retry pair was worse than a stale string -
with neither flag given, `retry_policy` stays None and `ingest/core.py` calls
the loader once, so "default: 3" told users quivra retried three times when it
did not retry at all.

These check the invariants rather than the three instances, so the next
mismatch fails here too.
"""

import re

import pytest

from quivra.cli.parser import create_parser


def test_secret_redaction_is_enabled_by_default_and_can_be_disabled():
    parser = create_parser()

    assert parser.parse_args([]).redact_secrets is True
    assert parser.parse_args(["--no-redact-secrets"]).redact_secrets is False


def _all_actions(parser, seen=None):
    """Every action in the parser, descending through subparsers."""
    seen = seen if seen is not None else []
    for action in parser._actions:
        seen.append(action)
        choices = getattr(action, "choices", None)
        if choices and hasattr(choices, "items"):
            for sub in choices.values():
                _all_actions(sub, seen)
    return seen


class TestHelpMatchesReality:
    def test_stated_defaults_match_actual_defaults(self):
        mismatches = []
        for action in _all_actions(create_parser()):
            if not action.option_strings or not action.help:
                continue
            match = re.search(r"default:\s*([^)\]]+)", action.help)
            if not match:
                continue
            stated = match.group(1).strip().rstrip(".").strip("'\"")
            # Prose defaults ("current dir", "stdout when omitted") describe a
            # meaning rather than a literal, so there is nothing to compare -
            # only single-token claims are checkable.
            if " " in stated:
                continue
            actual = str(action.default)
            if stated.lower() != actual.lower():
                mismatches.append(
                    f"{action.option_strings[0]}: help says {stated!r}, actual {actual!r}"
                )
        assert not mismatches, "help text disagrees with the parser: " + "; ".join(
            mismatches
        )

    def test_every_default_is_among_its_choices(self):
        bad = []
        for action in _all_actions(create_parser()):
            choices = getattr(action, "choices", None)
            if not choices or hasattr(choices, "items"):
                continue
            if action.default is not None and action.default not in choices:
                bad.append(
                    f"{action.option_strings or action.dest}: {action.default!r}"
                )
        assert not bad, "defaults outside their choices: " + "; ".join(bad)


class TestEverySubcommandIsWired:
    def test_no_subcommand_is_unreachable(self):
        """A subcommand with no handler parses and then does nothing."""
        import inspect

        from quivra.cli import main as main_mod

        parser = create_parser()
        source = inspect.getsource(main_mod)
        subparsers = next(
            a.choices
            for a in parser._actions
            if a.choices and hasattr(a.choices, "items")
        )

        unwired = []
        for name, sub in subparsers.items():
            has_func = "func" in (sub._defaults or {})
            dispatched = f'args.command == "{name}"' in source
            nested = any(
                "func" in (s._defaults or {})
                for a in sub._actions
                if getattr(a, "choices", None) and hasattr(a.choices, "items")
                for s in a.choices.values()
            )
            if not (has_func or dispatched or nested):
                unwired.append(name)
        assert not unwired, f"subcommands with no handler: {unwired}"

    @pytest.mark.parametrize(
        "command",
        [
            "contract",
            "create-plugin",
            "diff",
            "doctor",
            "export-dbt",
            "generate",
            "infer",
            "init",
            "lineage",
            "migrate",
            "plugins",
            "profile",
            "watch",
        ],
    )
    def test_the_command_is_registered(self, command):
        subparsers = next(
            a.choices
            for a in create_parser()._actions
            if a.choices and hasattr(a.choices, "items")
        )
        assert command in subparsers
