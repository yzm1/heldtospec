import sys

import pytest

from heldtospec.config.utils import substitute_env_vars
from heldtospec.errors import ConfigError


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
    with pytest.raises(ConfigError, match="Missing configuration: MISSING_VAR"):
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
    with pytest.raises(ConfigError, match="Missing configuration: MISSING_NO_DEFAULT"):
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


# --- Added by the config/utils.py audit ------------------------------------
#
# `${VAR:-default}` borrows the shell's `:-`, which means "unset **or empty**".
# heldtospec treated it as "unset" only, so a variable set to the empty string beat
# its own default:
#
#   DATA_PATH unset          -> path = '/data/real.csv'
#   DATA_PATH set to empty   -> path = ''            <- bash gives the default
#   DATA_PATH set            -> path = '/data/real.csv'
#
# CI systems routinely export a declared-but-unpopulated variable as the empty
# string (a missing GitHub Actions secret interpolates to ""), so the default
# was skipped exactly when it was needed, and the run died with
# "Path is not a file: ." naming a path the user never wrote.


class TestDefaultAppliesToEmptyValues:
    def test_empty_value_uses_the_default(self, monkeypatch):
        from heldtospec.config.utils import substitute_env_vars

        monkeypatch.setenv("MAYBE_EMPTY", "")
        assert substitute_env_vars("${MAYBE_EMPTY:-fallback}") == "fallback"

    def test_unset_still_uses_the_default(self, monkeypatch):
        from heldtospec.config.utils import substitute_env_vars

        monkeypatch.delenv("MAYBE_EMPTY", raising=False)
        assert substitute_env_vars("${MAYBE_EMPTY:-fallback}") == "fallback"

    def test_a_real_value_still_wins(self, monkeypatch):
        from heldtospec.config.utils import substitute_env_vars

        monkeypatch.setenv("MAYBE_EMPTY", "real")
        assert substitute_env_vars("${MAYBE_EMPTY:-fallback}") == "real"

    @pytest.mark.skipif(
        sys.platform == "win32",
        reason="bash on Windows is Git Bash or WSL, not the shell this compares with",
    )
    def test_it_matches_the_shell(self, monkeypatch):
        """The operator is borrowed, so the semantics should be too."""
        import subprocess

        from heldtospec.config.utils import substitute_env_vars

        for value, script in (
            (None, 'unset X; echo "${X:-fallback}"'),
            ("", 'X=""; echo "${X:-fallback}"'),
            ("real", 'X=real; echo "${X:-fallback}"'),
        ):
            if value is None:
                monkeypatch.delenv("X", raising=False)
            else:
                monkeypatch.setenv("X", value)
            shell = subprocess.run(
                ["bash", "-c", script], capture_output=True, text=True
            ).stdout.strip()
            assert substitute_env_vars("${X:-fallback}") == shell, (
                f"X={value!r}: heldtospec and bash disagree"
            )

    def test_the_plain_form_is_unchanged(self, monkeypatch):
        """With no default there is nothing to fall back to: empty stays empty."""
        from heldtospec.config.utils import substitute_env_vars

        monkeypatch.setenv("MAYBE_EMPTY", "")
        assert substitute_env_vars("value: '${MAYBE_EMPTY}'") == "value: ''"

    def test_a_config_default_survives_an_empty_ci_variable(
        self, tmp_path, monkeypatch
    ):
        """The reachable path: the run used to die on a path nobody wrote."""
        from heldtospec.cli.config_loader import load_configs_from_paths

        data = tmp_path / "real.csv"
        data.write_text("v\n1\n2\n3\n", encoding="utf-8")
        cfg = tmp_path / "c.yaml"
        cfg.write_text(
            f"""sources:
  - name: s
    files: [{{alias: main, path: ${{DATA_PATH:-{data}}}}}]
validate:
  - name: t
    dataset: s
    scope: each_column
    checks: [row_count]
""",
            encoding="utf-8",
        )
        monkeypatch.setenv("DATA_PATH", "")
        config = load_configs_from_paths([cfg])
        assert config.data_sources[0].files[0].path == str(data)
