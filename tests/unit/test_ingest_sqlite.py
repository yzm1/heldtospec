import sqlite3
from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.errors import DataIngestError
from heldtospec.ingest.sqlite import _get_sqlite_query, read_sqlite


@pytest.fixture
def sqlite_db(tmp_path):
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE users (id INTEGER, name TEXT)")
    cursor.execute("INSERT INTO users VALUES (1, 'Alice')")
    cursor.execute("INSERT INTO users VALUES (2, 'Bob')")
    conn.commit()
    conn.close()
    return str(db_path)


def test_get_sqlite_query():
    assert _get_sqlite_query("users", None, None) == "SELECT * FROM users"
    assert "SELECT * FROM users" in _get_sqlite_query("users", None, "id > 5")
    assert "WHERE id > 5" in _get_sqlite_query("users", None, "id > 5")

    assert (
        _get_sqlite_query(None, "SELECT id FROM users", None) == "SELECT id FROM users"
    )
    # Query takes precedence
    assert _get_sqlite_query("users", "SELECT 1", None) == "SELECT 1"

    with pytest.raises(DataIngestError):
        _get_sqlite_query(None, None, None)


def test_read_sqlite_with_table(sqlite_db):
    # This should use connectorx if available, or fallback to sqlite3
    lf = read_sqlite(sqlite_db, table="users")
    df = lf.collect()
    assert df.height == 2
    assert df.columns == ["id", "name"]
    assert df.filter(pl.col("name") == "Alice")["id"][0] == 1


def test_read_sqlite_with_query(sqlite_db):
    lf = read_sqlite(sqlite_db, query="SELECT name FROM users WHERE id = 2")
    df = lf.collect()
    assert df.height == 1
    assert df.columns == ["name"]
    assert df["name"][0] == "Bob"


def test_read_sqlite_missing_file():
    with pytest.raises(FileNotFoundError):
        read_sqlite("non_existent.db", table="users")


def test_read_sqlite_fallback_logic(sqlite_db):
    # Mock pl.read_database_uri to raise ImportError (simulating missing connectorx)
    with patch(
        "polars.read_database_uri", side_effect=ImportError("connectorx not found")
    ):
        # Should fall back to sqlite3 via pl.read_database
        # We can spy on pl.read_database to ensure it was called
        with patch("polars.read_database", wraps=pl.read_database) as mock_read_db:
            lf = read_sqlite(sqlite_db, table="users")
            df = lf.collect()

            assert df.height == 2
            mock_read_db.assert_called_once()

            # Verify arguments passed to read_database
            call_args = mock_read_db.call_args
            assert call_args.kwargs["query"] == "SELECT * FROM users"
            # connection should be a sqlite3.Connection object
            connection = call_args.kwargs["connection"]
            assert isinstance(connection, sqlite3.Connection)
            with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
                connection.execute("SELECT 1")


def test_read_sqlite_connectorx_error_propagation(sqlite_db):
    # If connectorx raises a non-ImportError, it should be propagated (wrapped in DataIngestError)
    # or handled. Our implementation currently catches ImportError only for fallback.
    # Let's verify that other errors are raised.

    with patch(
        "polars.read_database_uri", side_effect=RuntimeError("Connection failed")
    ):
        with pytest.raises(DataIngestError) as excinfo:
            read_sqlite(sqlite_db, table="users")
        assert "Error reading SQLite with connectorx" in str(excinfo.value)


# --- Added by the ingest/sqlite.py audit ------------------------------------
#
# Same defect as duckdb.py: `table` was interpolated into SQL unquoted, so a
# name carrying a quote and a semicolon produced a second statement. `query`
# and `row_filter` are deliberate SQL fragments and are unchanged.


class TestTableNamesCannotInjectSql:
    def test_a_hostile_table_name_is_refused(self):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.sqlite import _get_sqlite_query

        with pytest.raises(DataIngestError, match="plain identifiers"):
            _get_sqlite_query('t"; DROP TABLE users; --', None, None)

    def test_a_plain_table_name_still_works(self):
        from heldtospec.ingest.sqlite import _get_sqlite_query

        assert _get_sqlite_query("events", None, None) == "SELECT * FROM events"

    def test_a_schema_qualified_name_still_works(self):
        from heldtospec.ingest.sqlite import _get_sqlite_query

        assert _get_sqlite_query("main.events", None, None) == (
            "SELECT * FROM main.events"
        )

    def test_a_row_filter_still_applies(self):
        """row_filter is a deliberate SQL fragment and is not an identifier."""
        from heldtospec.ingest.sqlite import _get_sqlite_query

        assert _get_sqlite_query("events", None, "amount > 0") == (
            "SELECT * FROM (SELECT * FROM events) AS _heldtospec_sub WHERE amount > 0"
        )

    def test_an_explicit_query_is_left_alone(self):
        from heldtospec.ingest.sqlite import _get_sqlite_query

        assert _get_sqlite_query(None, "SELECT 1 FROM t", None) == "SELECT 1 FROM t"
