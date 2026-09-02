import json
import sys
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.cli.main import main


def test_cli_diff_json_output(tmp_path, capsys):
    df1 = pl.DataFrame({"a": [1]})
    df2 = pl.DataFrame({"a": [2]})

    p1 = tmp_path / "old.csv"
    p2 = tmp_path / "new.csv"

    df1.write_csv(p1)
    df2.write_csv(p2)

    test_args = ["heldtospec", "diff", str(p1), str(p2), "--format", "json"]

    with patch.object(sys, "argv", test_args):
        with pytest.raises(SystemExit) as cm:
            main()
        assert cm.value.code == 0

    captured = capsys.readouterr()
    output = json.loads(captured.out)

    assert output["dataset_name"] == "old.csv vs new.csv"
    assert "schema_diff" in output
    assert "stats_diff" in output
