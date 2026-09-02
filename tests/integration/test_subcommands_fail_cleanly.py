"""Every subcommand must reject a bad invocation without a traceback.

Thirteen subcommands are the least-travelled part of the CLI, so they were swept
as a group: `--help` on each, and each invoked with a missing config and no
required arguments. All thirteen behave - `--help` exits 0, and every command
that needs positional arguments reports the usage error and exits 2 with no
traceback. Nothing crashed and nothing hung.

What the sweep *did* surface is that exit `2` carries two meanings. `argparse`
uses it for a usage error, which is the long-standing convention, and heldtospec's
own `ExitCode.DATA_ERROR` is also `2`. `docs/CLI.md` documented only the second,
so a caller routing `2` to whoever owns the data would misattribute a typo in the
command line.

That is now written down rather than changed. Remapping usage errors onto `1`
would make `2` unambiguous, but it would deviate from a convention every caller
already relies on; the trade-off is recorded in the audit log as a maintainer
decision. These tests pin the behaviour the documentation now claims, so the two
cannot drift apart.
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

SUBCOMMANDS = [
    "init",
    "contract",
    "watch",
    "lineage",
    "generate",
    "diff",
    "profile",
    "infer",
    "migrate",
    "plugins",
    "create-plugin",
    "export-dbt",
    "doctor",
]


def _run(*args, cwd=None):
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", *args],
        cwd=cwd or REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=200,
    )
    return completed.returncode, completed.stdout + completed.stderr


def test_the_sweep_covers_every_subcommand():
    """Derived from the parser, so a new subcommand is noticed here rather than
    going unswept - findings 449, 462 and 466."""
    from heldtospec.cli.parser import create_parser

    subparsers = [
        action
        for action in create_parser()._actions
        if hasattr(action, "choices") and action.choices and action.dest == "command"
    ]
    assert subparsers, "no subcommand group found on the parser"
    assert set(subparsers[0].choices) == set(SUBCOMMANDS), (
        f"unswept: {sorted(set(subparsers[0].choices) - set(SUBCOMMANDS))}; "
        f"stale: {sorted(set(SUBCOMMANDS) - set(subparsers[0].choices))}"
    )


@pytest.mark.parametrize("command", SUBCOMMANDS)
def test_help_works(command):
    exit_code, output = _run(command, "--help")
    assert exit_code == 0
    assert "Traceback" not in output


@pytest.mark.parametrize("command", SUBCOMMANDS)
def test_a_bad_invocation_does_not_traceback(command, tmp_path):
    """A traceback is never an acceptable answer to a mistyped command - it
    tells the user nothing and looks like a crash in the tool."""
    exit_code, output = _run("-c", str(tmp_path / "absent.yaml"), command, cwd=tmp_path)
    assert "Traceback" not in output, output[-800:]
    assert exit_code in (0, 1, 2), exit_code


@pytest.mark.parametrize(
    "argv",
    [
        ("--no-such-flag",),
        ("--timeout", "notanumber"),
        ("nosuchcommand",),
    ],
    ids=["unknown-flag", "bad-flag-value", "unknown-subcommand"],
)
def test_a_usage_error_exits_two(argv):
    """The documented ambiguity. If this ever stops being 2, `docs/CLI.md` is
    wrong and needs updating with it."""
    exit_code, output = _run(*argv)
    assert exit_code == 2
    assert "Traceback" not in output


def test_a_data_error_also_exits_two(tmp_path):
    """The other half of the collision, asserted alongside so the pair is
    visible in one place."""
    import polars as pl

    pl.DataFrame({"v": [1.0]}).write_parquet(tmp_path / "present.parquet")
    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {tmp_path / 'absent.parquet'}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n",
        encoding="utf-8",
    )
    exit_code, _ = _run("-c", str(config))
    assert exit_code == 2


def test_the_two_are_distinguishable_on_stderr(tmp_path):
    """The documentation tells callers how to tell them apart. That advice has
    to be true, or it is worse than saying nothing."""
    usage_code, usage_output = _run("--no-such-flag")
    assert usage_code == 2
    assert "usage:" in usage_output
    assert "error:" in usage_output

    config = tmp_path / "c.yaml"
    config.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {tmp_path / 'absent.parquet'}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n",
        encoding="utf-8",
    )
    data_code, data_output = _run("-c", str(config))
    assert data_code == 2

    # A usage error is argparse's own output and stops before the run begins; a
    # data error goes through the logger. "heldtospec]" as a discriminator was my
    # first attempt and was wrong - argparse's own usage line ends options with
    # "]", so it matched both.
    assert "usage:" not in data_output
    assert "Task 'Load source" in data_output


class TestInitNeedsATerminal:
    """`heldtospec init` runs an interactive wizard, and it is the first command a
    new user runs - frequently from a Dockerfile, a CI step or a script.

    With stdin not a terminal, the wizard prompted into a closed stream and the
    command died with an unhandled `EOFError` and a full Python traceback:

        File ".../rich/console.py", line 2185, in input
            result = input()
        EOFError: EOF when reading a line

    That reads as a crash in the tool rather than "this command needs a
    terminal", and it buries `--non-interactive`, which already existed for
    exactly this case.
    """

    def test_a_non_interactive_stdin_gets_a_message_not_a_traceback(self, tmp_path):
        completed = subprocess.run(
            [sys.executable, "-m", "heldtospec", "init"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=200,
        )
        output = completed.stdout + completed.stderr
        assert "Traceback" not in output, output[-900:]
        assert "EOFError" not in output
        assert completed.returncode == 1

    def test_the_message_names_the_flag_that_solves_it(self, tmp_path):
        """An error that does not say what to do next is only half an error."""
        completed = subprocess.run(
            [sys.executable, "-m", "heldtospec", "init"],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=200,
        )
        assert "--non-interactive" in completed.stdout + completed.stderr

    def test_non_interactive_still_writes_a_config(self, tmp_path):
        """The guard against over-correction: the documented escape hatch must
        keep working from the same non-terminal context."""
        target = tmp_path / "generated.yaml"
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec",
                "init",
                "--non-interactive",
                "-o",
                str(target),
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=200,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert target.exists()

    def test_the_generated_config_is_usable(self, tmp_path):
        """A scaffold that does not parse is worse than no scaffold."""
        import yaml

        target = tmp_path / "generated.yaml"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec",
                "init",
                "--non-interactive",
                "-o",
                str(target),
            ],
            cwd=tmp_path,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=200,
        )
        parsed = yaml.safe_load(target.read_text(encoding="utf-8"))
        assert isinstance(parsed, dict) and parsed, parsed
