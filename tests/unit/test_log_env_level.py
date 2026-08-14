"""Tests for log-level resolution and .env handling.

Regression cover for two defects:

1. SECURITY: `get_log_level_from_env` split the *entire* .env file on the first
   "=", so on any multi-line file the "value" became the rest of the file and
   was echoed to stderr in the invalid-level warning. `.env` is by convention
   where secrets live, and the parse happens at import time, so merely running
   any quivra command in such a directory leaked them.
2. Both documented environment variables (QUIVRA_LOG_LEVEL, LOG_LEVEL) were
   ignored; only a .env file in the CWD was consulted.
"""

from pathlib import Path

import pytest

from quivra.log import get_log_level_from_env

_ENV_VARS = ("QUIVRA_LOG_LEVEL", "LOG_LEVEL")


@pytest.fixture(autouse=True)
def _clear_env(monkeypatch):
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def _write_env(tmp_path: Path, text: str) -> Path:
    p = tmp_path / ".env"
    p.write_text(text, encoding="utf-8")
    return p


def test_multiline_env_file_parses_log_level(tmp_path):
    """The realistic case: LOG_LEVEL alongside other keys."""
    env = _write_env(
        tmp_path,
        "LOG_LEVEL=DEBUG\nAWS_SECRET_ACCESS_KEY=supersecret123\nDB_PASSWORD=hunter2\n",
    )
    assert get_log_level_from_env(env) == "DEBUG"


def test_secrets_in_env_file_are_never_returned(tmp_path):
    """The returned value must be the level alone - never other lines.

    The old parser returned 'DEBUG\\nAWS_SECRET_ACCESS_KEY=SUPERSECRET123\\n...'
    which was then printed to stderr.
    """
    env = _write_env(
        tmp_path, "LOG_LEVEL=INFO\nAWS_SECRET_ACCESS_KEY=supersecret123\n"
    )
    result = get_log_level_from_env(env)
    assert "SUPERSECRET" not in result.upper()
    assert "\n" not in result
    assert result == "INFO"


def test_log_level_not_present_in_env_file_falls_back(tmp_path):
    env = _write_env(tmp_path, "AWS_SECRET_ACCESS_KEY=supersecret123\n")
    result = get_log_level_from_env(env)
    assert result == "INFO"
    assert "SUPERSECRET" not in result.upper()


def test_comments_and_blank_lines_ignored(tmp_path):
    env = _write_env(tmp_path, "# a comment\n\n  \nLOG_LEVEL=WARNING\n")
    assert get_log_level_from_env(env) == "WARNING"


def test_quoted_values_are_unwrapped(tmp_path):
    env = _write_env(tmp_path, 'LOG_LEVEL="DEBUG"\n')
    assert get_log_level_from_env(env) == "DEBUG"


@pytest.mark.parametrize("var", _ENV_VARS)
def test_documented_env_vars_are_honoured(tmp_path, monkeypatch, var):
    """Both documented spellings must work - neither did before."""
    monkeypatch.setenv(var, "DEBUG")
    assert get_log_level_from_env(tmp_path / "nonexistent.env") == "DEBUG"


def test_namespaced_var_takes_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIVRA_LOG_LEVEL", "WARNING")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    assert get_log_level_from_env(tmp_path / "nonexistent.env") == "WARNING"


def test_env_var_beats_env_file(tmp_path, monkeypatch):
    env = _write_env(tmp_path, "LOG_LEVEL=ERROR\n")
    monkeypatch.setenv("QUIVRA_LOG_LEVEL", "DEBUG")
    assert get_log_level_from_env(env) == "DEBUG"


def test_missing_file_returns_default(tmp_path):
    assert get_log_level_from_env(tmp_path / "nope.env") == "INFO"


def test_directory_instead_of_file_returns_default(tmp_path):
    """is_file() guard: a directory named .env must not raise."""
    d = tmp_path / ".env"
    d.mkdir()
    assert get_log_level_from_env(d) == "INFO"
