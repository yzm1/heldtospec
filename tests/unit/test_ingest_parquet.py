import polars as pl
import pytest

from quivra.ingest.loaders import get_loader
from quivra.ingest.parquet import read_parquet


def test_read_parquet_simple(tmp_path):
    """Test reading a simple parquet file."""
    df = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
    file_path = tmp_path / "test.parquet"
    df.write_parquet(file_path)

    lazy_df = read_parquet(str(file_path))
    assert isinstance(lazy_df, pl.LazyFrame)

    result = lazy_df.collect()
    assert result.equals(df)


def test_read_parquet_extensions(tmp_path):
    """Test that all parquet extensions are registered."""
    df = pl.DataFrame({"a": [1]})

    for ext in [".parquet", ".pq", ".parq"]:
        file_path = tmp_path / f"test{ext}"
        df.write_parquet(file_path)

        loader = get_loader(ext)
        assert loader is not None
        lazy_df = loader(str(file_path))
        assert lazy_df.collect().equals(df)


def test_read_parquet_missing_file():
    """Test reading a missing parquet file raises error (from Polars)."""
    # Polars raises ComputeError or FileNotFoundError depending on version/context when collecting
    # But scan_parquet might not raise immediately until collect, or might raise if file doesn't exist.
    # Let's check behavior.

    # In recent Polars, scan_parquet might check file existence.
    with pytest.raises(Exception):
        read_parquet("non_existent_file.parquet").collect()


def test_read_parquet_types(tmp_path):
    """Test reading parquet with various data types."""
    from datetime import date, datetime

    df = pl.DataFrame(
        {
            "int": [1, 2, 3],
            "float": [1.1, 2.2, 3.3],
            "string": ["a", "b", "c"],
            "bool": [True, False, True],
            "date": [date(2023, 1, 1), date(2023, 1, 2), date(2023, 1, 3)],
            "datetime": [
                datetime(2023, 1, 1, 10, 0),
                datetime(2023, 1, 2, 11, 0),
                datetime(2023, 1, 3, 12, 0),
            ],
            "list": [[1, 2], [3, 4], [5, 6]],
            "nulls": [1, None, 3],
        }
    )

    file_path = tmp_path / "types.parquet"
    df.write_parquet(file_path)

    lazy_df = read_parquet(str(file_path))
    result = lazy_df.collect()

    # Check schema and data
    assert result.schema["int"] == pl.Int64
    assert result.schema["float"] == pl.Float64
    assert result.schema["string"] == pl.String
    assert result.schema["bool"] == pl.Boolean
    assert result.schema["date"] == pl.Date
    assert result.schema["datetime"] == pl.Datetime
    assert result.schema["list"] == pl.List(pl.Int64)

    # Check null handling
    assert result["nulls"][1] is None

    # Check equality
    assert result.equals(df)
