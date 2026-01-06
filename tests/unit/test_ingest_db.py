from unittest.mock import patch

import polars as pl
import pytest

from quivra.config import DatabaseSource
from quivra.errors import DataIngestError
from quivra.ingest import load_source
from quivra.ingest.db import _read_database, _validate_db_uri


def test_validate_db_uri_success():
    """Test _validate_db_uri with valid schemes."""
    valid_uris = [
        "postgres://user:pass@host/db",
        "postgresql://user:pass@host/db",
        "mysql://user:pass@host/db",
        "sqlite:///:memory:",
        "mssql://host/db",
    ]
    for uri in valid_uris:
        _validate_db_uri(uri)  # Should not raise


def test_validate_db_uri_invalid_format():
    """Test _validate_db_uri with invalid format."""
    with pytest.raises(DataIngestError, match="Must contain '://' separator"):
        _validate_db_uri("invalid_uri_format")


def test_validate_db_uri_unsupported_scheme():
    """Test _validate_db_uri with unsupported scheme."""
    with pytest.raises(DataIngestError, match="Unsupported database scheme: 'mongodb'"):
        _validate_db_uri("mongodb://localhost:27017/db")


def test_read_database_missing_dependency():
    """Test _read_database raises helpful error when connectorx is missing."""
    with patch("polars.read_database_uri", side_effect=ImportError("connectorx")):
        with pytest.raises(
            DataIngestError, match=r"Please install it with: pip install 'quivra\[db\]'"
        ):
            _read_database("postgres://localhost/db", "SELECT 1")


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

    with patch("quivra.ingest.plugins._read_database") as mock_read_db:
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

    with patch("quivra.ingest.plugins._read_database") as mock_read_db:
        mock_read_db.return_value = mock_df.lazy()

        lf = load_source(source)

        res = lf.collect()
        assert "alpha" in res.columns
        assert "a" not in res.columns
