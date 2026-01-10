import sqlite3

import polars as pl
import pytest

from quivra.config import FileSource
from quivra.ingest.core import load_source


def test_file_source_row_filter(tmp_path):
    """Test that row_filter is applied correctly to FileSource (Parquet)."""
    # Setup Parquet
    df = pl.DataFrame({"id": [1, 2, 3, 4], "val": [10, 20, 30, 40]})
    file_path = tmp_path / "test_filter.parquet"
    df.write_parquet(file_path)

    # Test row_filter
    fs = FileSource(alias="test_fs", path=str(file_path), row_filter="id > 2")
    lf = load_source(fs)
    res = lf.collect()
    assert res.height == 2
    assert sorted(res["id"].to_list()) == [3, 4]

    # Test row_query alias (backward compatibility) inside config
    # Pydantic alias populates the field
    fs2 = FileSource(alias="test_fs_legacy", path=str(file_path), row_query="id < 3")
    assert fs2.row_filter == "id < 3"
    lf2 = load_source(fs2)
    res2 = lf2.collect()
    assert res2.height == 2
    assert sorted(res2["id"].to_list()) == [1, 2]


def test_sqlite_row_filter(tmp_path):
    """Test that row_filter is applied correctly to SQLite sources."""
    # Setup SQLite
    db_path = tmp_path / "test_filter.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE data (id INTEGER, val INTEGER)")
    conn.executemany(
        "INSERT INTO data VALUES (?, ?)", [(1, 10), (2, 20), (3, 30), (4, 40)]
    )
    conn.commit()
    conn.close()

    # Test row_filter via FileSource (SqliteFilePlugin) with table
    fs = FileSource(
        alias="test_sqlite", path=str(db_path), table="data", row_filter="id > 2"
    )
    lf = load_source(fs)
    res = lf.collect()
    assert res.height == 2
    assert sorted(res["id"].to_list()) == [3, 4]

    # Test row_filter with explicit query
    fs2 = FileSource(
        alias="test_sqlite_q",
        path=str(db_path),
        query="SELECT * FROM data",
        row_filter="val < 30",
    )
    lf2 = load_source(fs2)
    res2 = lf2.collect()
    assert res2.height == 2
    assert sorted(res2["id"].to_list()) == [1, 2]


def test_jsonl_filter_pushdown(tmp_path):
    """Test that filter pushdown works for JSONL (NDJSON)."""
    data = [
        '{"id": 1, "status": "active"}',
        '{"id": 2, "status": "inactive"}',
        '{"id": 3, "status": "active"}',
    ]
    p = tmp_path / "data.jsonl"
    p.write_text("\n".join(data))

    fs = FileSource(alias="jsonl", path=str(p), row_filter="status = 'active'")
    lf = load_source(fs)
    res = lf.collect()

    assert res.height == 2
    assert sorted(res["id"].to_list()) == [1, 3]
