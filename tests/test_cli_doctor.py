from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console

from quivra.cli.doctor import (
    check_config,
    check_dependencies,
    check_environment,
    run_doctor,
)
from quivra.errors import ConfigError


@pytest.fixture
def mock_console():
    return MagicMock(spec=Console)


def test_check_dependencies_quiet_no_issues(mock_console):
    with patch("quivra.cli.doctor.get_installed_version", return_value="1.0.0"):
        check_dependencies(mock_console, quiet=True)
    # Should not print anything if no issues
    mock_console.print.assert_not_called()


def test_check_dependencies_quiet_with_issues(mock_console):
    # Simulate missing 'polars' (Core)
    def mock_get_version(pkg):
        return None if pkg == "polars" else "1.0.0"

    with patch("quivra.cli.doctor.get_installed_version", side_effect=mock_get_version):
        check_dependencies(mock_console, quiet=True)

    # Should print table because core pkg is missing
    assert mock_console.print.call_count >= 1


def test_check_environment_quiet(mock_console):
    with patch.dict("os.environ", {"QUIVRA_TEST": "val"}, clear=True):
        check_environment(mock_console, quiet=True)
    mock_console.print.assert_not_called()

    with patch.dict("os.environ", {}, clear=True):
        check_environment(mock_console, quiet=True)
    mock_console.print.assert_not_called()


def test_check_config_valid_quiet(mock_console, tmp_path):
    config_file = tmp_path / "test_config.yaml"
    config_file.touch()

    with patch("quivra.cli.doctor.load_configs_from_paths") as mock_load:
        mock_load.return_value = MagicMock(datasets=[], checks=[])
        check_config(mock_console, str(config_file), quiet=True)

    mock_console.print.assert_not_called()


def test_check_config_invalid_quiet(mock_console, tmp_path):
    config_file = tmp_path / "test_config.yaml"
    config_file.touch()

    with patch(
        "quivra.cli.doctor.load_configs_from_paths",
        side_effect=ConfigError("Bad config"),
    ):
        check_config(mock_console, str(config_file), quiet=True)

    # Error should be printed
    mock_console.print.assert_called()
