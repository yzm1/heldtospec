import os

import pytest

from quivra.config_utils import substitute_env_vars
from quivra.errors import ConfigError


def test_substitute_env_vars_simple(monkeypatch):
    monkeypatch.setenv("MY_VAR", "my_value")
    content = "path: ${MY_VAR}/data.csv"
    assert substitute_env_vars(content) == "path: my_value/data.csv"


def test_substitute_env_vars_default(monkeypatch):
    monkeypatch.delenv("MISSING_VAR", raising=False)
    content = "path: ${MISSING_VAR:-default_path}/data.csv"
    assert substitute_env_vars(content) == "path: default_path/data.csv"


def test_substitute_env_vars_missing_no_default(monkeypatch):
    monkeypatch.delenv("MISSING_VAR", raising=False)
    content = "path: ${MISSING_VAR}/data.csv"
    with pytest.raises(ConfigError, match="Missing environment variable: MISSING_VAR"):
        substitute_env_vars(content)


def test_substitute_env_vars_multiple(monkeypatch):
    monkeypatch.setenv("HOST", "localhost")
    monkeypatch.setenv("PORT", "5432")
    content = "uri: postgres://${HOST}:${PORT}/db"
    assert substitute_env_vars(content) == "uri: postgres://localhost:5432/db"


def test_substitute_env_vars_empty_default(monkeypatch):
    monkeypatch.delenv("EMPTY_VAR", raising=False)
    content = "prefix: '${EMPTY_VAR:-}'"
    assert substitute_env_vars(content) == "prefix: ''"


def test_substitute_env_vars_repeated(monkeypatch):
    """Test that the same variable can be used multiple times."""
    monkeypatch.setenv("BASE_PATH", "/data")
    content = """
input: ${BASE_PATH}/input.csv
output: ${BASE_PATH}/output.csv
backup: ${BASE_PATH}/backup/
"""
    expected = """
input: /data/input.csv
output: /data/output.csv
backup: /data/backup/
"""
    assert substitute_env_vars(content) == expected


def test_substitute_env_vars_nested_default(monkeypatch):
    """Test that defaults with variable references are not recursively substituted.

    This documents current behavior: the substitution is single-pass, so defaults
    containing ${VAR} syntax are used literally, not recursively substituted.
    """
    monkeypatch.setenv("FALLBACK_PATH", "/default")
    monkeypatch.delenv("PRIMARY_PATH", raising=False)
    # The default value itself contains a variable reference
    content = "path: ${PRIMARY_PATH:-${FALLBACK_PATH}}"
    # Current behavior: PRIMARY_PATH is missing, use default literally
    # (recursive substitution is not performed)
    assert substitute_env_vars(content) == "path: ${FALLBACK_PATH}"


def test_substitute_env_vars_multiple_missing_some_with_defaults(monkeypatch):
    """Test mixed scenario: some vars present, some missing with defaults, some missing without."""
    monkeypatch.setenv("PRESENT_VAR", "present")
    monkeypatch.delenv("MISSING_WITH_DEFAULT", raising=False)
    monkeypatch.delenv("MISSING_NO_DEFAULT", raising=False)

    # This should fail because MISSING_NO_DEFAULT has no default
    content = "val1: ${PRESENT_VAR}, val2: ${MISSING_WITH_DEFAULT:-default}, val3: ${MISSING_NO_DEFAULT}"
    with pytest.raises(
        ConfigError, match="Missing environment variable: MISSING_NO_DEFAULT"
    ):
        substitute_env_vars(content)


def test_substitute_env_vars_empty_string_value(monkeypatch):
    """Test that empty string values are handled correctly."""
    monkeypatch.setenv("EMPTY_STRING", "")
    content = "value: '${EMPTY_STRING}'"
    assert substitute_env_vars(content) == "value: ''"


def test_substitute_env_vars_with_special_chars(monkeypatch):
    """Test that variables with special characters in values are handled."""
    monkeypatch.setenv("SPECIAL_VAR", "path/with-dashes_and.dots")
    content = "location: ${SPECIAL_VAR}"
    assert substitute_env_vars(content) == "location: path/with-dashes_and.dots"
