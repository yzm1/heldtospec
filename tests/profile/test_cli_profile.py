import json
import sys
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.cli.main import main


def test_cli_profile_command(tmp_path, capsys):
    df = pl.DataFrame({"a": [1, 2, 3]})
    p = tmp_path / "data.parquet"
    df.write_parquet(p)

    test_args = ["heldtospec", "profile", str(p), "--format", "json"]

    with patch.object(sys, "argv", test_args):
        with pytest.raises(SystemExit) as cm:
            main()
        assert cm.value.code == 0

    captured = capsys.readouterr()
    output = json.loads(captured.out)

    assert output["name"] == "data.parquet"
    assert output["row_count"] == 3
    assert "a" in output["columns"]
