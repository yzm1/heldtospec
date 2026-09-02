from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console

from heldtospec.cli.doctor import (
    check_config,
    check_dependencies,
    check_environment,
    run_doctor,
)
from heldtospec.config.models import RootConfig
from heldtospec.errors import ConfigError


@pytest.fixture
def mock_console():
    return MagicMock(spec=Console)


def test_check_dependencies_quiet_no_issues(mock_console):
    with patch("heldtospec.cli.doctor.get_installed_version", return_value="1.0.0"):
        check_dependencies(mock_console, quiet=True)
    # Should not print anything if no issues
    mock_console.print.assert_not_called()


def test_check_dependencies_quiet_with_issues(mock_console):
    # Simulate missing 'polars' (Core)
    def mock_get_version(pkg):
        return None if pkg == "polars" else "1.0.0"

    with patch(
        "heldtospec.cli.doctor.get_installed_version", side_effect=mock_get_version
    ):
        check_dependencies(mock_console, quiet=True)

    # Should print table because core pkg is missing
    assert mock_console.print.call_count >= 1


def test_numpy_is_a_diagnosed_core_dependency(mock_console):
    def mock_get_version(package):
        return None if package == "numpy" else "1.0.0"

    with patch(
        "heldtospec.cli.doctor.get_installed_version", side_effect=mock_get_version
    ):
        issues_found = check_dependencies(mock_console, quiet=True)

    assert issues_found is True
    mock_console.print.assert_called()


def test_check_environment_quiet(mock_console):
    with patch.dict("os.environ", {"HELDTOSPEC_TEST": "val"}, clear=True):
        check_environment(mock_console, quiet=True)
    mock_console.print.assert_not_called()

    with patch.dict("os.environ", {}, clear=True):
        check_environment(mock_console, quiet=True)
    mock_console.print.assert_not_called()


def test_check_config_valid_quiet(mock_console, tmp_path):
    config_file = tmp_path / "test_config.yaml"
    config_file.touch()

    # A real RootConfig, not `MagicMock(datasets=[], checks=[])`. Those two
    # attribute names come from the old summary code that doctor.py records as
    # never having existed on RootConfig, so the mock described a shape the
    # program never produced. It survived only while `check_config` did
    # nothing with the config beyond loading it; now that it validates one,
    # a mock reports itself invalid ("MagicMock is not JSON serializable").
    with patch("heldtospec.cli.doctor.load_configs_from_paths") as mock_load:
        mock_load.return_value = RootConfig()
        check_config(mock_console, str(config_file), quiet=True)

    mock_console.print.assert_not_called()


def test_check_config_invalid_quiet(mock_console, tmp_path):
    config_file = tmp_path / "test_config.yaml"
    config_file.touch()

    with patch(
        "heldtospec.cli.doctor.load_configs_from_paths",
        side_effect=ConfigError("Bad config"),
    ):
        check_config(mock_console, str(config_file), quiet=True)

    # Error should be printed
    mock_console.print.assert_called()


# --- Added by the cli/doctor.py audit -------------------------------------
#
# `heldtospec doctor` exited 0 unconditionally: run_doctor returned None and
# main.py called sys.exit(0), so it printed "Configuration invalid" and then
# told the caller everything was fine. check_dependencies computed
# `issues_found` and dropped it on the floor.
#
# Its env-var masking used its own list - SECRET/KEY/PASSWORD/TOKEN - which
# missed `pwd` and `auth`, so HELDTOSPEC_DB_PWD and HELDTOSPEC_AUTH were printed in
# clear in the output people paste into bug reports.
#
# And the config summary read config.datasets / config.checks, neither of
# which exists on RootConfig, so it never printed.

import io

from heldtospec.errors import ExitCode

# `check_environment` and `run_doctor` are imported at the top of this file.
# The private `_looks_like_a_secret` is imported inside the two tests that
# need it, so the rest of the module still collects against an older build -
# a module-level import of a new private helper turns every teeth check into
# a collection error and hides which behaviours actually regressed.


class TestExitCode:
    def test_invalid_config_is_reported(self, tmp_path):
        bad = tmp_path / "bad.yaml"
        bad.write_text("sources:\n  - name: d\n    bogus_field: 1\n", encoding="utf-8")
        assert run_doctor(config_path=str(bad), quiet=True) != ExitCode.SUCCESS

    def test_missing_config_is_reported(self, tmp_path):
        assert run_doctor(config_path=str(tmp_path / "nope.yaml"), quiet=True) != 0

    def test_valid_config_succeeds(self, tmp_path):
        good = tmp_path / "good.yaml"
        good.write_text("sources: []\nvalidate: []\n", encoding="utf-8")
        assert run_doctor(config_path=str(good), quiet=True) == ExitCode.SUCCESS

    def test_no_config_succeeds(self):
        """The risk of this change is failing a healthy environment."""
        assert run_doctor(config_path=None, quiet=True) == ExitCode.SUCCESS


class TestSecretMasking:
    @staticmethod
    def _render_env(monkeypatch, **env):
        for key in list(__import__("os").environ):
            if key.startswith("HELDTOSPEC_"):
                monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        buf = io.StringIO()
        check_environment(Console(file=buf, width=200, no_color=True), quiet=False)
        return buf.getvalue()

    def test_pwd_and_auth_are_masked(self, monkeypatch):
        out = self._render_env(
            monkeypatch,
            HELDTOSPEC_DB_PWD="hunter2",
            HELDTOSPEC_AUTH="bearer-abc123",
            HELDTOSPEC_API_TOKEN="t0ps3cret",
        )
        for secret in ("hunter2", "bearer-abc123", "t0ps3cret"):
            assert secret not in out, f"{secret!r} was printed in clear"

    def test_non_secret_values_are_still_shown(self, monkeypatch):
        """Masking everything would make the diagnostic useless."""
        out = self._render_env(monkeypatch, HELDTOSPEC_LOG_LEVEL="INFO")
        assert "INFO" in out

    def test_masking_matches_the_shared_credential_vocabulary(self):
        from heldtospec.cli.doctor import _looks_like_a_secret
        from heldtospec.errors import _CREDENTIAL_KEYS

        for key in _CREDENTIAL_KEYS:
            assert _looks_like_a_secret(f"HELDTOSPEC_{key.upper()}"), key

    def test_a_plain_name_is_not_treated_as_a_secret(self):
        from heldtospec.cli.doctor import _looks_like_a_secret  # noqa: PLC0415

        assert not _looks_like_a_secret("HELDTOSPEC_LOG_LEVEL")
        assert not _looks_like_a_secret("HELDTOSPEC_CACHE_DIR")


class TestConfigSummary:
    def test_summary_prints_real_counts(self, tmp_path):
        cfg = tmp_path / "c.yaml"
        cfg.write_text(
            "sources:\n"
            "  - name: d\n"
            "    files: [{alias: main, path: d.csv}]\n"
            "validate:\n"
            "  - name: t\n"
            "    dataset: d\n"
            "    scope: table\n"
            "    checks: [row_count]\n",
            encoding="utf-8",
        )
        buf = io.StringIO()
        from heldtospec.cli.doctor import check_config

        check_config(Console(file=buf, width=200, no_color=True), str(cfg), quiet=False)
        out = buf.getvalue()
        assert "Data sources: 1" in out
        assert "Analysis tasks: 1" in out
