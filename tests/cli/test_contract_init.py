from pathlib import Path
from unittest.mock import MagicMock

import polars as pl
import pytest
import yaml

from quivra.cli.contract_init import handle_contract_init


@pytest.fixture
def mock_args(tmp_path):
    args = MagicMock()
    data_path = tmp_path / "data.csv"
    pl.DataFrame({"id": [1, 2], "role": ["admin", "user"]}).write_csv(data_path)
    args.path = str(data_path)
    args.name = "test_contract"
    args.output = None
    return args


def test_contract_init_stdout(mock_args, capsys):
    handle_contract_init(mock_args)
    captured = capsys.readouterr()
    assert "name: test_contract" in captured.out
    assert "schema:" in captured.out
    assert "name: id" in captured.out
    assert "type: integer" in captured.out


def test_contract_init_file_output(mock_args, tmp_path):
    out_file = tmp_path / "contract.yaml"
    mock_args.output = str(out_file)

    handle_contract_init(mock_args)

    assert out_file.exists()
    content = out_file.read_text()
    data = yaml.safe_load(content)

    assert data["contract"]["name"] == "test_contract"
    assert len(data["contract"]["schema"]["columns"]) == 2
