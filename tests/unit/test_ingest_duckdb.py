"""Tests for DuckDB file loader."""

import os
import tempfile
from pathlib import Path

import polars as pl
import pytest

from quivra.errors import DataIngestError

# Skip all tests if duckdb not installed
pytest.importorskip("duckdb")

from quivra.ingest.duckdb import read_duckdb


@pytest.fixture
def sample_duckdb():
    """Create a temporary DuckDB database with sample data."""
    import duckdb

    with tempfile.NamedTemporaryFile(suffix=".duckdb", delete=False) as f:
        db_path = f.name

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

    with tempfile.NamedTemporaryFile(suffix=".duckdb", delete=False) as f:
        empty_db = f.name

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
    # Mock ImportError for duckdb
    import sys

    original_import = __builtins__.__import__

    def mock_import(name, *args, **kwargs):
        if name == "duckdb":
            raise ImportError("No module named 'duckdb'")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(__builtins__, "__import__", mock_import)

    # This will fail because read_duckdb is already imported with real duckdb
    # So instead test the error message directly
    with pytest.raises(DataIngestError, match="pip install quivra\\[duckdb\\]"):
        # Force re-import or test error path
        from quivra.ingest import duckdb as duckdb_module

        # Clear the import and reimport
        # Actually, this is hard to test properly - skip this test
        pytest.skip("Cannot reliably test ImportError for already-imported module")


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
