import os

import duckdb
import polars as pl
import pytest

from quivra.config import DatabaseSource, DataSourceDefinition, FileSource, JoinRule
from quivra.ingest import load_source


@pytest.fixture
def duckdb_file(tmp_path):
    db_path = tmp_path / "test.duckdb"
    con = duckdb.connect(str(db_path))
    con.execute("CREATE TABLE users (id INTEGER, name VARCHAR)")
    con.execute("INSERT INTO users VALUES (1, 'Alice'), (2, 'Bob')")
    con.close()
    return str(db_path)


def test_duckdb_file_source_basic(duckdb_file):
    source = FileSource(
        alias="duck_users",
        path=duckdb_file,
    )
    defn = DataSourceDefinition(name="test", files=[source])

    lf = load_source(source)
    assert isinstance(lf, pl.LazyFrame)
    df = lf.collect()
    assert df.shape == (2, 2)
    assert df["name"][0] == "Alice"


def test_duckdb_file_source_with_query(duckdb_file):
    source = FileSource(
        alias="duck_users_query",
        path=duckdb_file,
        query="SELECT * FROM users WHERE id = 2",
    )
    defn = DataSourceDefinition(name="test", files=[source])

    lf = load_source(source)
    df = lf.collect()
    assert df.shape == (1, 2)
    assert df["name"][0] == "Bob"


def test_duckdb_file_source_with_table(duckdb_file):
    # Create a second table
    con = duckdb.connect(duckdb_file)
    con.execute("CREATE TABLE items (id INTEGER, item VARCHAR)")
    con.execute("INSERT INTO items VALUES (1, 'Apple')")
    con.close()

    source = FileSource(alias="duck_items", path=duckdb_file, table="items")
    defn = DataSourceDefinition(name="test", files=[source])

    lf = load_source(source)
    df = lf.collect()
    assert df.shape == (1, 2)
    assert df["item"][0] == "Apple"


def test_duckdb_database_source(duckdb_file):
    # Test via database source abstraction (URI)
    uri = f"duckdb://{duckdb_file}"
    source = DatabaseSource(
        alias="duck_db_source", connection_uri=uri, query="SELECT * FROM users"
    )
    defn = DataSourceDefinition(name="test", files=[source])

    lf = load_source(source)
    df = lf.collect()
    assert df.shape == (2, 2)
    assert df["name"][0] == "Alice"


def test_duckdb_database_source_with_row_filter(duckdb_file):
    uri = f"duckdb://{duckdb_file}"
    source = DatabaseSource(
        alias="duck_db_source_filter",
        connection_uri=uri,
        query="SELECT * FROM users",
        row_filter="id > 1",
    )
    defn = DataSourceDefinition(name="test", files=[source])

    lf = load_source(source)
    df = lf.collect()
    assert df.shape == (1, 2)
    assert df["name"][0] == "Bob"
