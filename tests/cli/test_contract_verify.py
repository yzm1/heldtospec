from importlib import import_module
from unittest.mock import MagicMock, patch

from heldtospec.cli.contract import verify_contract
from heldtospec.contracts.mapper import CheckDefinition, CompilationResult
from heldtospec.errors import ConfigError, ExitCode

#: `verify` compiles through `compile_contract` now, which reports undefended
#: promises alongside the checks. Only non-emptiness matters here: these tests
#: are about the exit code the pipeline's verdict produces.
_ANY_CHECK = CheckDefinition(dataset="d", scope="table", metric="row_count")


@patch("heldtospec.cli.contract.load_contract")
@patch("heldtospec.cli.contract.compile_contract")
@patch("heldtospec.cli.contract.checks_to_v1_config")
@patch.object(import_module("heldtospec.cli.main"), "run_pipeline")
@patch("heldtospec.cli.contract.console")
def test_verify_contract_success(
    mock_console, mock_run, mock_v1, mock_checks, mock_load, tmp_path
):
    contract_path = tmp_path / "contract.yaml"
    data_path = tmp_path / "data.csv"

    mock_contract = MagicMock()
    mock_contract.contract.name = "test_contract"
    mock_load.return_value = mock_contract

    mock_checks.return_value = CompilationResult(checks=[_ANY_CHECK])
    mock_v1.return_value = MagicMock()

    mock_run.return_value = (MagicMock(), ExitCode.SUCCESS, [])

    exit_code = verify_contract(contract_path, data_path)

    assert exit_code == ExitCode.SUCCESS
    mock_load.assert_called_once_with(contract_path)
    mock_checks.assert_called_once()
    mock_v1.assert_called_once()
    mock_run.assert_called_once()
    mock_console.print.assert_called()


@patch("heldtospec.cli.contract.load_contract")
@patch("heldtospec.cli.contract.compile_contract")
@patch("heldtospec.cli.contract.checks_to_v1_config")
@patch.object(import_module("heldtospec.cli.main"), "run_pipeline")
@patch("heldtospec.cli.contract.console")
def test_verify_contract_failure(
    mock_console, mock_run, mock_v1, mock_checks, mock_load, tmp_path
):
    contract_path = tmp_path / "contract.yaml"
    data_path = tmp_path / "data.csv"

    mock_contract = MagicMock()
    mock_load.return_value = mock_contract
    mock_checks.return_value = CompilationResult(checks=[_ANY_CHECK])
    mock_run.return_value = (MagicMock(), ExitCode.THRESHOLD_VIOLATION, [])

    exit_code = verify_contract(contract_path, data_path)

    assert exit_code == ExitCode.THRESHOLD_VIOLATION
    mock_console.print.assert_called()


@patch("heldtospec.cli.contract.load_contract")
@patch("heldtospec.cli.contract.console")
def test_verify_contract_load_error(mock_console, mock_load, tmp_path):
    contract_path = tmp_path / "contract.yaml"
    data_path = tmp_path / "data.csv"

    mock_load.side_effect = ConfigError("Invalid")

    exit_code = verify_contract(contract_path, data_path)

    assert exit_code == ExitCode.CONFIG_ERROR
