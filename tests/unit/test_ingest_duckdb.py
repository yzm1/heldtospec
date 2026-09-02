"""Tests for DuckDB file loader."""

import builtins
import os
import tempfile

import polars as pl
import pytest

from heldtospec.errors import DataIngestError

# Skip all tests if duckdb not installed
pytest.importorskip("duckdb")

from heldtospec.ingest.duckdb import read_duckdb


@pytest.fixture
def sample_duckdb():
    """Create a temporary DuckDB database with sample data."""
    import duckdb

    # Create temp file path - DuckDB will create the file itself
    temp_dir = tempfile.gettempdir()
    db_path = os.path.join(temp_dir, f"test_duckdb_{os.getpid()}.duckdb")

    try:
        # Create database with sample data
        con = duckdb.connect(db_path)
        con.execute("""
            CREATE TABLE sales (
                id INTEGER,
                product VARCHAR,
                amount DECIMAL(10,2),
                region VARCHAR
            )
        """)
        con.execute("""
            INSERT INTO sales VALUES
                (1, 'Widget', 100.50, 'US'),
                (2, 'Gadget', 250.00, 'EU'),
                (3, 'Widget', 150.75, 'US'),
                (4, 'Tool', 75.25, 'APAC')
        """)
        con.execute("""
            CREATE TABLE customers (
                id INTEGER,
                name VARCHAR,
                country VARCHAR
            )
        """)
        con.execute("""
            INSERT INTO customers VALUES
                (1, 'Alice', 'USA'),
                (2, 'Bob', 'UK'),
                (3, 'Charlie', 'Japan')
        """)
        con.close()

        yield db_path
    finally:
        # Cleanup
        if os.path.exists(db_path):
            os.unlink(db_path)


def test_read_duckdb_with_table(sample_duckdb):
    """Test reading a specific table from DuckDB."""
    lf = read_duckdb(sample_duckdb, table="sales")
    df = lf.collect()

    assert df.shape == (4, 4)
    assert set(df.columns) == {"id", "product", "amount", "region"}
    assert df["product"].to_list() == ["Widget", "Gadget", "Widget", "Tool"]


def test_read_duckdb_with_query(sample_duckdb):
    """Test reading with custom SQL query."""
    lf = read_duckdb(sample_duckdb, query="SELECT * FROM sales WHERE region = 'US'")
    df = lf.collect()

    assert df.shape == (2, 4)
    assert all(df["region"] == "US")


def test_read_duckdb_auto_first_table(sample_duckdb):
    """Test auto-reading first table when no table/query specified."""
    lf = read_duckdb(sample_duckdb)
    df = lf.collect()

    # Should read "customers" (alphabetically first) or "sales"
    # DuckDB SHOW TABLES returns tables in creation order usually
    assert df.shape[0] > 0
    assert len(df.columns) >= 3


def test_read_duckdb_table_and_query_conflict(sample_duckdb):
    """Test that specifying both table and query raises error."""
    with pytest.raises(DataIngestError, match="either 'table' or 'query', not both"):
        read_duckdb(sample_duckdb, table="sales", query="SELECT * FROM customers")


def test_read_duckdb_file_not_found():
    """Test error handling when file doesn't exist."""
    with pytest.raises(FileNotFoundError, match="DuckDB file not found"):
        read_duckdb("nonexistent.duckdb", table="sales")


def test_read_duckdb_invalid_query(sample_duckdb):
    """Test error handling for invalid SQL."""
    with pytest.raises(DataIngestError, match="DuckDB query failed"):
        read_duckdb(sample_duckdb, query="SELECT * FROM nonexistent_table")


def test_read_duckdb_no_tables():
    """Test error when database has no tables."""
    import duckdb

    # Create temp file path - DuckDB will create the file itself
    temp_dir = tempfile.gettempdir()
    empty_db = os.path.join(temp_dir, f"empty_test_{os.getpid()}.duckdb")

    try:
        # Create empty database
        con = duckdb.connect(empty_db)
        con.close()

        with pytest.raises(DataIngestError, match="No tables found"):
            read_duckdb(empty_db)
    finally:
        if os.path.exists(empty_db):
            os.unlink(empty_db)


def test_read_duckdb_returns_lazyframe(sample_duckdb):
    """Test that loader returns a LazyFrame."""
    result = read_duckdb(sample_duckdb, table="sales")
    assert isinstance(result, pl.LazyFrame)


def test_read_duckdb_complex_query(sample_duckdb):
    """Test reading with complex SQL (JOIN, aggregation)."""
    lf = read_duckdb(
        sample_duckdb,
        query="""
            SELECT region, COUNT(*) as count, SUM(amount) as total
            FROM sales
            GROUP BY region
            ORDER BY total DESC
        """,
    )
    df = lf.collect()

    assert df.shape == (3, 3)  # 3 regions
    assert set(df.columns) == {"region", "count", "total"}
    # US should be first (highest total: 100.50 + 150.75 = 251.25)
    assert df["region"][0] == "US"


def test_duckdb_not_installed_error(monkeypatch, sample_duckdb):
    """Test error message when duckdb package not installed."""
    real_import = builtins.__import__

    def import_without_duckdb(name, *args, **kwargs):
        if name == "duckdb":
            raise ImportError("duckdb intentionally hidden")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_without_duckdb)
    with pytest.raises(DataIngestError, match=r"heldtospec\[duckdb\]"):
        read_duckdb(sample_duckdb, table="sales")


def test_read_duckdb_query_with_parameters(sample_duckdb):
    """Test that SQL queries can filter data effectively."""
    # Test various SQL features
    lf = read_duckdb(
        sample_duckdb,
        query="""
            SELECT product, SUM(amount) as total_sales
            FROM sales
            WHERE amount > 100
            GROUP BY product
        """,
    )
    df = lf.collect()

    assert df.shape[0] >= 1  # At least one product has sales > 100
    assert "product" in df.columns
    assert "total_sales" in df.columns


# --- Added by the ingest/duckdb.py audit ------------------------------------
#
# `table` comes from user config and was pasted into SQL unquoted:
#
#     SELECT * FROM t"; DROP TABLE users; --
#
# `query` and `row_filter` are SQL fragments the user writes deliberately, so
# they stay as they are; a table *name* is not, and quoting it correctly would
# need dialect awareness, so anything that is not a plain identifier is
# refused. The same guard covers ingest/sqlite.py and the `cols` list in
# ingest/db.py - one rule in ingest/utils.py rather than three copies.


class TestTableNamesCannotInjectSql:
    def test_a_hostile_table_name_is_refused(self):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.duckdb import _get_duckdb_query

        with pytest.raises(DataIngestError, match="plain identifiers"):
            _get_duckdb_query("/tmp/x.duckdb", table='t"; DROP TABLE users; --')

    def test_a_semicolon_is_refused(self):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.duckdb import _get_duckdb_query

        with pytest.raises(DataIngestError):
            _get_duckdb_query("/tmp/x.duckdb", table="t; DROP TABLE users")

    def test_a_plain_table_name_still_works(self):
        """The risk of the guard is refusing names that were fine."""
        from heldtospec.ingest.duckdb import _get_duckdb_query

        assert _get_duckdb_query("/tmp/x.duckdb", table="events") == (
            "SELECT * FROM events"
        )

    def test_a_schema_qualified_name_still_works(self):
        from heldtospec.ingest.duckdb import _get_duckdb_query

        assert _get_duckdb_query("/tmp/x.duckdb", table="main.events") == (
            "SELECT * FROM main.events"
        )

    def test_an_explicit_query_is_left_alone(self):
        """`query` is a SQL fragment by design."""
        from heldtospec.ingest.duckdb import _get_duckdb_query

        sql = "SELECT a, b FROM t WHERE x > 1"
        assert _get_duckdb_query("/tmp/x.duckdb", query=sql) == sql
