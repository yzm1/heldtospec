import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock
from quivra.cli.contract import verify_contract
from quivra.errors import ExitCode, ConfigError

@patch("quivra.cli.contract.load_contract")
@patch("quivra.cli.contract.contract_to_checks")
@patch("quivra.cli.contract.checks_to_v1_config")
@patch("quivra.cli.main.run_pipeline")
@patch("quivra.cli.contract.console")
def test_verify_contract_success(mock_console, mock_run, mock_v1, mock_checks, mock_load, tmp_path):
    contract_path = tmp_path / "contract.yaml"
    data_path = tmp_path / "data.csv"
    
    mock_contract = MagicMock()
    mock_contract.contract.name = "test_contract"
    mock_load.return_value = mock_contract
    
    mock_checks.return_value = ["check1"]
    mock_v1.return_value = MagicMock()
    
    mock_run.return_value = (MagicMock(), ExitCode.SUCCESS)
    
    exit_code = verify_contract(contract_path, data_path)
    
    assert exit_code == ExitCode.SUCCESS
    mock_load.assert_called_once_with(contract_path)
    mock_checks.assert_called_once()
    mock_v1.assert_called_once()
    mock_run.assert_called_once()
    mock_console.print.assert_called()

@patch("quivra.cli.contract.load_contract")
@patch("quivra.cli.contract.contract_to_checks")
@patch("quivra.cli.contract.checks_to_v1_config")
@patch("quivra.cli.main.run_pipeline")
@patch("quivra.cli.contract.console")
def test_verify_contract_failure(mock_console, mock_run, mock_v1, mock_checks, mock_load, tmp_path):
    contract_path = tmp_path / "contract.yaml"
    data_path = tmp_path / "data.csv"
    
    mock_contract = MagicMock()
    mock_load.return_value = mock_contract
    mock_checks.return_value = ["check1"]
    mock_run.return_value = (MagicMock(), ExitCode.THRESHOLD_VIOLATION)
    
    exit_code = verify_contract(contract_path, data_path)
    
    assert exit_code == ExitCode.THRESHOLD_VIOLATION
    mock_console.print.assert_called()

@patch("quivra.cli.contract.load_contract")
@patch("quivra.cli.contract.console")
def test_verify_contract_load_error(mock_console, mock_load, tmp_path):
    contract_path = tmp_path / "contract.yaml"
    data_path = tmp_path / "data.csv"
    
    mock_load.side_effect = ConfigError("Invalid")
    
    exit_code = verify_contract(contract_path, data_path)
    
    assert exit_code == ExitCode.CONFIG_ERROR
