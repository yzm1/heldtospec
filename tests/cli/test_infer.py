import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import polars as pl
import pytest
import yaml

from quivra.cli.infer import handle_infer_command


@pytest.fixture
def mock_args(tmp_path):
    args = MagicMock()
    # Create valid csv
    data_path = tmp_path / "data.csv"
    pl.DataFrame({"a": [1, 2], "b": ["x", "y"]}).write_csv(data_path)
    args.path = str(data_path)
    args.output = None
    args.strictness = "moderate"
    return args


def test_infer_command_stdout(mock_args, capsys):
    handle_infer_command(mock_args)
    captured = capsys.readouterr()
    assert "version: '0.2'" in captured.out
    assert "name: inferred_schema_check" in captured.out


def test_infer_command_file_output(mock_args, tmp_path):
    out_file = tmp_path / "config.yaml"
    mock_args.output = str(out_file)
    handle_infer_command(mock_args)

    assert out_file.exists()
    content = out_file.read_text()
    assert "version: '0.2'" in content

    # Parse yaml to verify validity
    data = yaml.safe_load(content)
    # V2 config: sources is a list, and path is in files list
    assert data["sources"][0]["files"][0]["path"] == str(mock_args.path)


def test_infer_command_strictness_relaxed(mock_args, capsys):
    mock_args.strictness = "relaxed"
    handle_infer_command(mock_args)
    captured = capsys.readouterr()
    assert "# Strictness: relaxed" in captured.out
