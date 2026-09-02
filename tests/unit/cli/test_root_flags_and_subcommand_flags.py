"""Which root flags a subcommand inherits, and which it shadows.

argparse applies a subparser's defaults *after* the parent has parsed, so any
flag declared in both places has the subparser's default overwrite whatever the
root already stored. Finding 469 was one instance: `heldtospec -c config.yaml doctor`
silently discarded the config and reported a clean bill of health.

This sweeps every such collision so the next one is found by a test rather than
by a user. There are nine, and they fall into three groups:

* **`doctor -c/--config`** — fixed in finding 469 with `argparse.SUPPRESS`, so
  the root value survives. Both orderings now agree.
* **`generate` and `export-dbt` `-c/--config`** — declared `required=True` on the
  subparser, so argparse *demands* the flag rather than defaulting it. The root
  ordering fails loudly with "the following arguments are required: -c", which is
  a clear error rather than a wrong answer. Verified, not fixed.
* **`--format` on `generate`, `diff` and `profile`** — each declares its own with
  narrower choices, and a root `--format` given first is accepted and discarded:
  `heldtospec --format json diff a b` renders console output. A real papercut, and
  deliberately **not** fixed. See the audit log; the note below records why.

Why `--format` is left alone. The fix is `default=argparse.SUPPRESS` on all four
declarations, plus tracking whether the root flag was explicit so a plain
`heldtospec diff a b` does not inherit the root default `table` — which no subcommand
here can produce. That was implemented, and
`tests/unit/cli/test_parser_consistency.py` rejected it: a flag's stated default
must match the parser's, and a default must be among its choices. `SUPPRESS`
violates both, in three places. Weakening two working invariants to fix a
formatting papercut is the wrong trade, so the behaviour is documented and pinned
here instead.
"""

import argparse

import pytest

from heldtospec.cli.parser import create_parser


def _collisions():
    root = create_parser()
    root_options = {
        option
        for action in root._actions
        for option in action.option_strings
        if option not in ("-h", "--help")
    }
    subparsers = [
        action
        for action in root._actions
        if isinstance(action, argparse._SubParsersAction)
    ]
    assert subparsers, "no subcommand group on the parser"

    found = []
    for name, parser in subparsers[0].choices.items():
        for action in parser._actions:
            for option in action.option_strings:
                if option in root_options:
                    found.append((name, option, action))
    return found


def test_the_sweep_finds_the_known_collisions():
    """Guards the guard: if this drops to zero the checks below prove nothing."""
    assert len(_collisions()) >= 8, _collisions()


@pytest.mark.parametrize("command", ["generate", "export-dbt"])
def test_a_shadowed_required_flag_is_demanded_not_defaulted(command):
    """These fail loudly rather than silently ignoring the root value."""
    actions = [
        action
        for name, option, action in _collisions()
        if name == command and option == "-c"
    ]
    assert actions, f"{command} no longer shadows -c"
    assert all(action.required for action in actions), (
        f"{command} shadows -c without requiring it, so a root -c would be "
        "silently discarded - finding 469's defect"
    )


def test_doctor_does_not_shadow_the_root_config():
    """Finding 469's fix, pinned at the parser level as well as end to end."""
    actions = [
        action
        for name, option, action in _collisions()
        if name == "doctor" and option == "-c"
    ]
    assert actions, "doctor no longer declares -c"
    assert all(action.default is argparse.SUPPRESS for action in actions), (
        "doctor's -c must use SUPPRESS or it overwrites the root value again"
    )


@pytest.mark.parametrize("command", ["diff", "profile", "generate"])
def test_the_format_shadowing_is_still_what_the_docstring_says(command):
    """Not an endorsement - a record. If someone makes these SUPPRESS, this test
    fails and sends them to the docstring above and to the audit log, where the
    trade-off against `test_parser_consistency.py` is written down."""
    actions = [
        action
        for name, option, action in _collisions()
        if name == command and option == "--format"
    ]
    assert actions, f"{command} no longer declares --format"
    assert all(action.default is not argparse.SUPPRESS for action in actions)
    assert all(action.default in action.choices for action in actions), (
        "a default outside its own choices is what test_parser_consistency.py forbids"
    )


def test_no_collision_is_both_optional_and_silently_defaulted():
    """The actual invariant. A shadowed flag must either be required (argparse
    demands it), use SUPPRESS (the root value survives), or be one of the
    `--format` cases recorded above. Anything else silently discards what the
    user typed."""
    recorded = {("diff", "--format"), ("profile", "--format"), ("generate", "--format")}
    offenders = []
    for name, option, action in _collisions():
        if action.required or action.default is argparse.SUPPRESS:
            continue
        if (name, option.lstrip("-").replace("format", "--format")) in recorded:
            continue
        if (name, option) in {(n, o) for n, o in recorded}:
            continue
        if option in ("--format",) and name in {n for n, _ in recorded}:
            continue
        offenders.append((name, option))
    assert not offenders, (
        f"subcommand flags that silently discard a root value: {offenders}"
    )
