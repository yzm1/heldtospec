"""`HELDTOSPEC_LOG_LEVEL` must reach the CLI, not just library callers.

`heldtospec.log` reads the variable at import and sets the logger level from it,
which made `get_log_level_from_env` easy to unit-test and made the variable
work for anyone using heldtospec as a library. The CLI then called
`configure_logging()`, which overwrote that level with a hardcoded
`logging.INFO`. So `HELDTOSPEC_LOG_LEVEL=ERROR heldtospec -c config.yaml` printed
every INFO line, while docs/ENV_REFERENCE.md documented the variable with no
hint that it did nothing here.

The existing tests in tests/unit/test_log_env_level.py all passed throughout,
because every one of them calls the helper. None of them ran the CLI. These
do.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import textwrap

import pytest

from heldtospec.cli.log import configure_logging
from heldtospec.log import LOGGER_NAME
from tests.conftest import isolated_env

_ENV_VARS = ("HELDTOSPEC_LOG_LEVEL", "LOG_LEVEL")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    """No ambient level from the developer's own shell."""
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)


@pytest.mark.parametrize("var", _ENV_VARS)
@pytest.mark.parametrize(
    ("value", "expected"),
    [("ERROR", logging.ERROR), ("WARNING", logging.WARNING), ("DEBUG", logging.DEBUG)],
)
def test_configure_logging_takes_its_level_from_the_environment(
    monkeypatch, var, value, expected
):
    monkeypatch.setenv(var, value)
    configure_logging()
    assert logging.getLogger(LOGGER_NAME).level == expected


def test_the_namespaced_variable_wins_over_the_generic_one(monkeypatch):
    monkeypatch.setenv("HELDTOSPEC_LOG_LEVEL", "ERROR")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    configure_logging()
    assert logging.getLogger(LOGGER_NAME).level == logging.ERROR


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"level_name": "INFO"}, logging.INFO),
        ({"quiet": True}, logging.ERROR),
        ({"verbosity": 1}, logging.DEBUG),
    ],
)
def test_explicit_flags_still_beat_the_environment(monkeypatch, kwargs, expected):
    """The variable is a default, not an override -- a flag on the command line
    is a more specific statement of intent than the ambient environment."""
    monkeypatch.setenv("HELDTOSPEC_LOG_LEVEL", "CRITICAL")
    configure_logging(**kwargs)
    assert logging.getLogger(LOGGER_NAME).level == expected


def test_an_unparseable_level_falls_back_rather_than_crashing(monkeypatch):
    monkeypatch.setenv("HELDTOSPEC_LOG_LEVEL", "not-a-level")
    configure_logging()
    assert logging.getLogger(LOGGER_NAME).level == logging.INFO


def test_the_real_cli_is_quiet_when_the_environment_says_so(tmp_path):
    """The end the unit tests above cannot reach: a real process, real argv.

    This is the assertion that would have caught the original bug. Everything
    above it exercises `configure_logging` directly, and a future refactor
    that stops the CLI from calling it would leave them all green.
    """
    data = tmp_path / "d.csv"
    data.write_text("a\n1\n2\n")
    config = tmp_path / "c.yaml"
    config.write_text(
        textwrap.dedent(f"""
        sources:
          - name: s
            files:
              - alias: main
                path: {data}
        validate:
          - name: t
            dataset: s
            scope: table
            checks:
              - row_count
        """)
    )

    def run(env_level: str | None) -> str:
        env = isolated_env(HOME=str(tmp_path))
        if env_level:
            env["HELDTOSPEC_LOG_LEVEL"] = env_level
        completed = subprocess.run(
            [sys.executable, "-m", "heldtospec", "-c", str(config)],
            capture_output=True,
            text=True,
            env=env,
            cwd=tmp_path,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        return completed.stderr

    noisy = run(None)
    assert "INFO" in noisy, "default run should still narrate; the premise is gone"

    quiet = run("ERROR")
    assert "INFO" not in quiet, (
        "HELDTOSPEC_LOG_LEVEL=ERROR left INFO records on stderr:\n" + quiet
    )
