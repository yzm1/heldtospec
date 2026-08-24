"""`setup_logging` was a second, dead way to configure logging - and a trap.

Nothing called it. An ast scan across `src/` and `tests/` found zero call
sites; its only references were its own `def`, the `__init__` re-export, and
`docs/plans/PLAN_logging_handlers.md:47` - *"Call `setup_logging` in
`src/quivra/cli/main.py`"* - a plan step never carried out. `cli/log.py`
grew the real implementation instead.

Dead code alone would be a tidy-up. What made it a defect is that the two had
diverged, and the dead one had none of the fixes the live one had earned. It
began by removing every existing handler, which throws away the
`RedactingFilter` that `--redact-secrets` installs::

    after configure_logging(redact_secrets=True)  redacting filters: 1
    after setup_logging(fmt=JSON)                 redacting filters: 0

    {"level": "ERROR", "message": "connecting with password=hunter2 token=abc123"}

It also hardcoded the logger name `"quivra"` where `quivra.log.LOGGER_NAME`
already holds it, and formatted text records differently from the live path.

Deleting it left `LogFormat` with no consumer at all, which is the other half
of this file: `cli/log.py` had been comparing `log_format == "json"` as a bare
string, and `cli/parser.py` listed `choices=["text", "json"]` by hand. Both now
come from the enum.
"""

import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"


class TestTheDeadEntryPointIsGone:
    def test_setup_logging_is_not_importable(self):
        with pytest.raises(ImportError):
            from quivra.observability import setup_logging  # noqa: F401

    def test_the_module_is_gone(self):
        assert not (SRC / "quivra" / "observability" / "setup.py").exists()

    def test_the_package_still_exports_what_it_defines(self):
        import quivra.observability as observability

        assert observability.__all__ == ["LogFormat", "QuivraJsonFormatter"]
        assert all(hasattr(observability, name) for name in observability.__all__)


class TestEveryExportedNameHasAConsumer:
    """The property. A package that exports something nothing uses is
    advertising an entry point that may have drifted from the real one - which
    is exactly what `setup_logging` had done."""

    def _references_outside_the_package(self, name: str) -> list[str]:
        found = []
        for path in sorted(SRC.rglob("*.py")):
            if "observability" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                named = isinstance(node, ast.Name) and node.id == name
                attributed = isinstance(node, ast.Attribute) and node.attr == name
                if named or attributed:
                    found.append(f"{path.name}:{node.lineno}")
        return found

    def test_the_scan_finds_references_at_all(self):
        """Guard: a scan that finds nothing would pass the test below for the
        wrong reason."""
        assert self._references_outside_the_package("QuivraJsonFormatter")

    @pytest.mark.parametrize("name", ["LogFormat", "QuivraJsonFormatter"])
    def test_it_is_used_somewhere_outside_observability(self, name):
        references = self._references_outside_the_package(name)
        assert references, f"{name} is exported but nothing in src/ uses it"


class TestTheCliChoicesComeFromTheEnum:
    """Passes at HEAD - the hand-written list happened to match. It is a
    property test guarding against the two drifting apart, not a regression
    test for a defect that had already bitten."""

    def test_the_parser_offers_exactly_the_enum_values(self):
        import argparse

        from quivra.cli.parser import create_parser
        from quivra.observability.types import LogFormat

        parser = create_parser()
        action = next(
            a
            for a in parser._actions
            if isinstance(a, argparse.Action)
            and "--log-format" in (a.option_strings or [])
        )
        assert list(action.choices) == [member.value for member in LogFormat]
        # The raw parser default is deliberately deferred so runtime.logging
        # can supply the format. cli.main resolves this to TEXT when neither
        # the CLI nor config explicitly chooses one.
        assert action.default is None

    def test_the_json_branch_is_selected_by_the_enum_value(self):
        """`log_format == LogFormat.JSON.value`, not a bare literal."""
        source = (SRC / "quivra" / "cli" / "log.py").read_text(encoding="utf-8")
        assert "LogFormat.JSON.value" in source
        assert 'log_format == "json"' not in source


class TestTheCliStillAcceptsBothFormats:
    @pytest.mark.parametrize("fmt", ["text", "json"])
    def test_a_valid_format_is_accepted(self, fmt):
        result = subprocess.run(
            [sys.executable, "-m", "quivra.cli.main", "--log-format", fmt, "--version"],
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert result.returncode == 0, result.stderr[-300:]

    def test_an_unknown_format_is_refused_by_the_parser(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "quivra.cli.main",
                "--log-format",
                "yaml",
                "--version",
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        assert result.returncode == 2
        assert "--log-format" in result.stderr
