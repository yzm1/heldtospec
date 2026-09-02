import json

import polars as pl
import pytest

from heldtospec.ingest.jsonl import read_jsonl
from heldtospec.ingest.loaders import get_loader


def test_read_jsonl_simple(tmp_path):
    """Test reading a simple jsonl file."""
    data = [{"a": 1, "b": "x"}, {"a": 2, "b": "y"}, {"a": 3, "b": "z"}]
    file_path = tmp_path / "test.jsonl"
    with open(file_path, "w") as f:
        for record in data:
            f.write(json.dumps(record) + "\n")

    lazy_df = read_jsonl(str(file_path))
    assert isinstance(lazy_df, pl.LazyFrame)

    result = lazy_df.collect()
    # Polars might infer types differently (e.g. Int64 vs Int32), but values should match
    expected = pl.DataFrame(data)
    assert result.equals(expected)


def test_read_jsonl_extensions(tmp_path):
    """Test that all jsonl extensions are registered."""
    data = [{"a": 1}]

    for ext in [".jsonl", ".ndjson"]:
        file_path = tmp_path / f"test{ext}"
        with open(file_path, "w") as f:
            f.write(json.dumps(data[0]) + "\n")

        loader = get_loader(ext)
        assert loader is not None
        lazy_df = loader(str(file_path))
        assert lazy_df.collect().equals(pl.DataFrame(data))


def test_read_jsonl_missing_file():
    """Test reading a missing jsonl file raises error."""
    # `pytest.raises(Exception)` accepted anything, including a NameError from
    # a typo in the test. All four low-level loaders surface a missing file as
    # FileNotFoundError; the wrapping into DataIngestError happens a layer up,
    # in `load_source`.
    with pytest.raises(FileNotFoundError):
        read_jsonl("non_existent_file.jsonl").collect()


def test_read_jsonl_types(tmp_path):
    """Test reading jsonl with various data types."""
    data = [
        {
            "int_col": 1,
            "float_col": 1.5,
            "str_col": "hello",
            "bool_col": True,
            "null_col": None,
        }
    ]

    file_path = tmp_path / "types.jsonl"
    with open(file_path, "w") as f:
        f.write(json.dumps(data[0]) + "\n")

    df = read_jsonl(str(file_path)).collect()

    assert df["int_col"].dtype == pl.Int64
    assert df["float_col"].dtype == pl.Float64
    assert df["str_col"].dtype == pl.String
    assert df["bool_col"].dtype == pl.Boolean
