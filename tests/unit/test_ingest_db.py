from unittest.mock import patch

import polars as pl
import pytest

from quivra.config import DatabaseSource
from quivra.errors import DataIngestError
from quivra.ingest import load_source
from quivra.ingest.db import _read_database


def test_read_database_success():
    """Test _read_database calls pl.read_database_uri correctly."""
    mock_df = pl.DataFrame({"a": [1, 2], "b": [3, 4]})

    with patch("polars.read_database_uri", return_value=mock_df) as mock_read:
        lf = _read_database(
            "postgres://user:pass@localhost:5432/db", "SELECT * FROM table"
        )

        assert isinstance(lf, pl.LazyFrame)
        # Check if the result matches the mock data
        assert lf.collect().equals(mock_df)

        mock_read.assert_called_once_with(
            query="SELECT * FROM table", uri="postgres://user:pass@localhost:5432/db"
        )


def test_read_database_failure():
    """Test _read_database raises DataIngestError on failure."""
    with patch("polars.read_database_uri", side_effect=Exception("Connection failed")):
        with pytest.raises(
            DataIngestError, match="Database read failed: Connection failed"
        ):
            _read_database("postgres://localhost/db", "SELECT * FROM table")


def test_load_source_database():
    """Test load_source with a DatabaseSource."""
    source = DatabaseSource(
        alias="db_source",
        connection_uri="sqlite:///:memory:",
        query="SELECT * FROM data",
        cols=["a"],
    )

    mock_df = pl.DataFrame({"a": [1, 2], "b": [3, 4]})

    with patch("quivra.ingest.core._read_database") as mock_read_db:
        mock_read_db.return_value = mock_df.lazy()

        lf = load_source(source)

        assert isinstance(lf, pl.LazyFrame)
        mock_read_db.assert_called_once_with("sqlite:///:memory:", "SELECT * FROM data")

        # Verify column selection happened (since cols=["a"])
        res = lf.collect()
        assert res.columns == ["a"]
        assert res.shape == (2, 1)


def test_load_source_database_rename():
    """Test load_source with DatabaseSource and renaming."""
    source = DatabaseSource(
        alias="db_source",
        connection_uri="sqlite:///:memory:",
        query="SELECT * FROM data",
        rename={"a": "alpha"},
    )

    mock_df = pl.DataFrame({"a": [1, 2]})

    with patch("quivra.ingest.core._read_database") as mock_read_db:
        mock_read_db.return_value = mock_df.lazy()

        lf = load_source(source)

        res = lf.collect()
        assert "alpha" in res.columns
        assert "a" not in res.columns
