import sys
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.cli.main import main


def test_cli_diff_command(tmp_path):
    # Create two parquet files
    df1 = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    df2 = pl.DataFrame({"a": [1, 2, 4], "b": ["x", "y", "w"]})

    p1 = tmp_path / "old.parquet"
    p2 = tmp_path / "new.parquet"

    df1.write_parquet(p1)
    df2.write_parquet(p2)

    test_args = ["heldtospec", "diff", str(p1), str(p2)]

    with patch.object(sys, "argv", test_args):
        with pytest.raises(SystemExit) as cm:
            main()
        assert cm.value.code == 0


def test_cli_diff_schema_only(tmp_path):
    df1 = pl.DataFrame({"a": [1]})
    df2 = pl.DataFrame({"a": [1], "b": [2]})

    p1 = tmp_path / "old.csv"
    p2 = tmp_path / "new.csv"

    df1.write_csv(p1)
    df2.write_csv(p2)

    test_args = ["heldtospec", "diff", str(p1), str(p2), "--schema-only"]

    with patch.object(sys, "argv", test_args):
        with pytest.raises(SystemExit) as cm:
            main()
        assert cm.value.code == 0
