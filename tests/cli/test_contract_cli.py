from unittest.mock import MagicMock, patch

from heldtospec.cli.contract import lint_contract
from heldtospec.errors import ConfigError, ExitCode


@patch("heldtospec.cli.contract.load_contract")
@patch("heldtospec.cli.contract.console")
def test_lint_contract_success(mock_console, mock_load, tmp_path):
    f = tmp_path / "contract.yaml"
    f.touch()

    mock_contract = MagicMock()
    mock_contract.contract.name = "test_contract"
    mock_contract.contract.version = "1.0.0"
    mock_contract.contract.owner.team = "data-team"
    mock_contract.contract.data_schema.columns = []

    mock_load.return_value = mock_contract

    exit_code = lint_contract(f)

    assert exit_code == ExitCode.SUCCESS
    mock_load.assert_called_once_with(f)
    mock_console.print.assert_called()


def test_lint_contract_accepts_optional_owner(tmp_path):
    path = tmp_path / "contract.yaml"
    path.write_text(
        """contract:
  name: no-owner
  version: "1"
  schema:
    columns:
      - name: id
        type: int
""",
        encoding="utf-8",
    )
    assert lint_contract(path) == ExitCode.SUCCESS


@patch("heldtospec.cli.contract.load_contract")
@patch("heldtospec.cli.contract.console")
def test_lint_contract_failure(mock_console, mock_load, tmp_path):
    f = tmp_path / "bad.yaml"
    f.touch()

    mock_load.side_effect = ConfigError("Invalid YAML")

    exit_code = lint_contract(f)

    assert exit_code == ExitCode.CONFIG_ERROR
    mock_console.print.assert_called()


@patch("heldtospec.cli.contract.load_contract")
@patch("heldtospec.cli.contract.console")
def test_lint_contract_unexpected_error(mock_console, mock_load, tmp_path):
    f = tmp_path / "error.yaml"
    f.touch()

    mock_load.side_effect = Exception("Boom")

    exit_code = lint_contract(f)

    assert exit_code == ExitCode.UNEXPECTED_ERROR
    mock_console.print.assert_called()
