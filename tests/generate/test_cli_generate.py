import os
import sys
import pytest
from unittest.mock import patch
from quivra.cli.main import main
import polars as pl

def test_cli_generate_command(tmp_path):
    # Create a temporary config file
    config_path = tmp_path / "config.yaml"
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    
    config_content = """
data_sources:
  - name: ds1
    files:
      - alias: f1
        path: data.csv
        cols: ["col1", "col2"]

analysis_tasks:
  - name: check1
    dataset: ds1
    scope: each_column
    columns:
      col1: ["min", "max"]
      col2: ["unique"]
    column_thresholds:
      col1:
        min: {min: 10}
        max: {max: 100}
"""
    config_path.write_text(config_content)
    
    # Mock sys.argv
    test_args = ["quivra", "generate", "-c", str(config_path), "--output", str(output_dir), "--rows", "ds1:20"]
    
    with patch.object(sys, 'argv', test_args):
        with pytest.raises(SystemExit) as cm:
            main()
        
        # Check exit code
        assert cm.value.code == 0
    
    # Check if file was created
    output_file = output_dir / "ds1.parquet"
    assert output_file.exists()
    
    # Verify content
    df = pl.read_parquet(output_file)
    assert df.height == 20
    assert "col1" in df.columns
    assert "col2" in df.columns
    assert df["col1"].min() >= 10
    assert df["col1"].max() <= 100
