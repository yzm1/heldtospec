"""DuckDB file loader for HeldToSpec.

Loads data from DuckDB database files (.duckdb, .db) into Polars LazyFrames.
"""

import os
from functools import lru_cache
from typing import Any

import polars as pl

from ..errors import DataIngestError
from ..resources import ManagedFileHandle
from .cache import CACHE_SIZE
from .loaders import register_loader
from .utils import validate_sql_identifiers


def _is_duckdb_file(path: str) -> bool:
    """
    Detect if a .db file is DuckDB (not SQLite).

    DuckDB files start with 'DUCK' magic bytes.
    SQLite files start with 'SQLite format 3\x00'.

    Args:
        path: Path to database file

    Returns:
        True if file is DuckDB format
    """
    try:
        with ManagedFileHandle(path, "rb") as f:
            header = f.read(16)  # 8-byte checksum + 4-byte magic, with room to spare

        # DuckDB writes an 8-byte checksum before its magic, so "DUCK" begins
        # at offset 8 - not at the start of the file. A real database created
        # by duckdb 1.5.5 begins:
        #
        #   b"\x06\xd7o'\xc2\xda\xb3\xb9DUCK@\x00\x00\x00..."
        #                             ^^^^ offset 8
        #
        # so `header.startswith(b"DUCK")` never matched and every DuckDB file
        # was reported "Unknown database file format". Offset 0 is still
        # accepted in case a future or older layout puts it there.
        if header[8:12] == b"DUCK" or header.startswith(b"DUCK"):
            return True
        # SQLite magic number
        if header.startswith(b"SQLite format 3"):
            return False

        # Unknown format
        raise DataIngestError(
            f"Unknown database file format: {path}. "
            "Expected a valid DuckDB or SQLite database."
        )
    except OSError as e:
        raise DataIngestError(f"Cannot read database file {path}: {e}") from e


def _get_duckdb_query(
    path: str, table: str | None = None, query: str | None = None
) -> str:
    """
    Build SQL query for DuckDB.

    Args:
        path: Database file path (for auto-detection)
        table: Table name to read
        query: Custom SQL query

    Returns:
        SQL query string

    Raises:
        DataIngestError: If both table and query specified, or neither specified
    """
    if table and query:
        raise DataIngestError(
            "DuckDB source: specify either 'table' or 'query', not both"
        )

    if query:
        return query

    if table:
        validate_sql_identifiers([table], kind="table", allow_qualified=True)
        return f"SELECT * FROM {table}"

    # Neither specified - will read first table (handled in read_duckdb)
    return ""


@register_loader([".duckdb"])  # Explicit .duckdb extension
def read_duckdb(
    path: str, table: str | None = None, query: str | None = None
) -> pl.LazyFrame:
    """
    Reads a DuckDB database file into a Polars LazyFrame.

    DuckDB Integration Strategy:
    1. Use duckdb.sql() to execute queries
    2. Convert to Polars via .pl() method (native integration)
    3. Return as LazyFrame for consistency with other loaders

    Args:
        path: Path to the DuckDB database file (.duckdb)
        table: Optional table name to read. If not specified, reads first table.
        query: Optional SQL query to execute instead of reading a table.
               Mutually exclusive with 'table'.

    Returns:
        Polars LazyFrame containing query results

    Raises:
        DataIngestError: If file not found, duckdb not installed, or query fails
        FileNotFoundError: If database file doesn't exist

    Examples:
        A plain block: these need a DuckDB database on disk, and DuckDB is an
        optional dependency, so the example cannot be executed everywhere the
        docstring is read.

        .. code-block:: python

            # Read an entire table
            df = read_duckdb("data/sales.duckdb", table="transactions")

            # Execute a custom query
            df = read_duckdb(
                "data/sales.duckdb",
                query="SELECT * FROM sales WHERE region = 'US'",
            )

            # Read the first table (auto-detect)
            df = read_duckdb("data/sales.duckdb")

    Notes:
        - Requires 'duckdb' package: pip install heldtospec[duckdb]
        - For .db files, auto-detection chooses between SQLite and DuckDB
        - The unambiguous .duckdb extension routes directly to this loader
    """
    # Check file exists
    if not os.path.exists(path):
        raise FileNotFoundError(f"DuckDB file not found: {path}")

    # Import duckdb (fail fast if not installed)
    try:
        import duckdb
    except ImportError as e:
        raise DataIngestError(
            "DuckDB support requires the 'duckdb' package. "
            "Install with: pip install heldtospec[duckdb]"
        ) from e

    # Build query
    sql = _get_duckdb_query(path, table, query)

    try:
        # Connect in read-only mode
        con = duckdb.connect(path, read_only=True)

        try:
            if sql:
                # Execute provided query
                df = con.sql(sql).pl()  # Returns Polars DataFrame
            else:
                # No table/query specified - read first table
                tables = con.execute("SHOW TABLES").fetchall()
                if not tables:
                    raise DataIngestError(f"No tables found in DuckDB file: {path}")

                first_table = tables[0][0]
                df = con.table(first_table).pl()

            # Convert to LazyFrame for consistency
            return df.lazy()

        finally:
            # Always close connection
            con.close()

    except duckdb.Error as e:
        # DuckDB-specific errors
        raise DataIngestError(
            f"DuckDB query failed for {path}: {e}\n"
            f"Query: {sql or '(auto-detect first table)'}"
        ) from e
    except Exception as e:
        # Unexpected errors
        raise DataIngestError(
            f"Unexpected error reading DuckDB file {path}: {e}"
        ) from e


def register_db_loader_with_detection() -> None:
    """
    Register .db extension with auto-detection logic.

    This function is called at import time to register a loader that
    distinguishes between SQLite and DuckDB files based on magic bytes.

    Note: This is registered separately from the @register_loader decorator
    to allow for custom detection logic.
    """
    from .loaders import _LOADER_REGISTRY

    @lru_cache(maxsize=CACHE_SIZE)
    def read_db_auto_detect(path: str, **kwargs: Any) -> pl.LazyFrame:
        """Auto-detect .db file type and delegate to appropriate loader."""
        if _is_duckdb_file(path):
            return read_duckdb(path, **kwargs)
        else:
            # Delegate to SQLite loader
            from .sqlite import read_sqlite

            return read_sqlite(path, **kwargs)

    # Register for .db extension (conflicts with SQLite, so we use detection)
    _LOADER_REGISTRY[".db"] = read_db_auto_detect


# Register .db auto-detection at module import
register_db_loader_with_detection()
