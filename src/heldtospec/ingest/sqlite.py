import os
import sqlite3
from contextlib import closing
from functools import lru_cache

import polars as pl

from ..errors import DataIngestError
from .cache import CACHE_SIZE
from .loaders import register_loader
from .utils import validate_sql_identifiers


def _get_sqlite_query(
    table: str | None, query: str | None, row_filter: str | None
) -> str:
    base_query = ""
    if query:
        base_query = query
    elif table:
        validate_sql_identifiers([table], kind="table", allow_qualified=True)
        base_query = f"SELECT * FROM {table}"
    else:
        raise DataIngestError(
            "SQLite source requires either 'table' or 'query' to be specified."
        )

    if row_filter:
        # Wrap safely
        return f"SELECT * FROM ({base_query}) AS _heldtospec_sub WHERE {row_filter}"
    return base_query


# `.db` is deliberately absent: it is ambiguous between SQLite and DuckDB, and
# `duckdb.register_db_loader_with_detection` claims it so the two can be told
# apart by magic bytes, delegating here for SQLite files. Registering it in both
# places made the winner depend on import order - sqlite.py is imported second,
# so it silently replaced the detector and every DuckDB `.db` file was handed to
# the SQLite reader.
@register_loader([".sqlite", ".sqlite3"])
@lru_cache(maxsize=CACHE_SIZE)
def read_sqlite(
    path: str,
    table: str | None = None,
    query: str | None = None,
    row_filter: str | None = None,
) -> pl.LazyFrame:
    """
    Reads a SQLite file into a Polars LazyFrame.

    Prioritizes 'connectorx' if available (via pl.read_database_uri).
    Falls back to standard 'sqlite3' library (via pl.read_database).

    Args:
        path: Path to the SQLite database file.
        table: Name of the table to read.
        query: SQL query to execute.
        row_filter: SQL WHERE clause to append.
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"SQLite file not found: {path}")

    sql = _get_sqlite_query(table, query, row_filter)

    # 1. Try connectorx (fastest)
    try:
        # Construct absolute URI for connectorx
        abs_path = os.path.abspath(path)
        uri = f"sqlite:///{abs_path}"

        # pl.read_database_uri uses connectorx by default
        # We use read_database_uri explicitly to leverage connectorx
        return pl.read_database_uri(query=sql, uri=uri).lazy()

    except ImportError:
        # connectorx not installed, fall back to sqlite3
        pass
    except Exception as e:
        # If connectorx fails for some reason (e.g. some specific sqlite feature),
        # connectorx is present but the read failed, which is a real error
        # rather than a missing optional dependency: a missing connectorx
        # surfaces as ImportError and is handled above. Propagate rather than
        # falling through to the sqlite3 path, so a genuine query or schema
        # fault is not silently retried by a different engine.
        raise DataIngestError(f"Error reading SQLite with connectorx: {e}") from e

    # 2. Fallback to sqlite3 (standard library)
    try:
        # `pl.read_database` reads eagerly, so the result is wrapped with
        # `.lazy()` to match the LazyFrame every other loader returns.
        #
        # A sqlite connection's context manager commits or rolls back but does
        # not close. Wrap it explicitly so fallback reads cannot leak a file
        # descriptor until garbage collection.
        with closing(sqlite3.connect(path)) as conn:
            return pl.read_database(query=sql, connection=conn).lazy()

    except Exception as e:
        raise DataIngestError(f"Error reading SQLite with sqlite3 fallback: {e}") from e
