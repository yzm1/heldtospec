import polars as pl

from ..errors import DataIngestError

# Supported schemes by connectorx (used by Polars)
SUPPORTED_SCHEMES = {
    "postgres",
    "postgresql",
    "mysql",
    "sqlite",
    "mssql",
    "oracle",
    "clickhouse",
    "redshift",
}


def _validate_db_uri(uri: str) -> None:
    """Validates that the URI scheme is supported."""
    if "://" not in uri:
        raise DataIngestError(
            f"Invalid database URI: '{uri}'. Must contain '://' separator."
        )

    scheme = uri.split("://")[0].lower()
    if scheme not in SUPPORTED_SCHEMES:
        raise DataIngestError(
            f"Unsupported database scheme: '{scheme}'. "
            f"Supported schemes: {', '.join(sorted(SUPPORTED_SCHEMES))}"
        )


def _read_database(
    uri: str, query: str, row_filter: str | None = None, cols: list[str] | None = None
) -> pl.LazyFrame:
    """Reads data from a database using a URI and query."""
    _validate_db_uri(uri)

    # Wrap query for filtering and projection
    if row_filter or cols:
        # If query ends with semicolon, strip it
        valid_query = query.strip().rstrip(";")

        select_clause = "*"
        if cols:
            # simple quoting might be needed, but assuming clear names for now
            # In a robust system, we would handle dialect-specific quoting
            select_clause = ", ".join(cols)

        where_clause = ""
        if row_filter:
            where_clause = f"WHERE {row_filter}"

        query = (
            f"SELECT {select_clause} FROM ({valid_query}) AS _quivra_sub {where_clause}"
        )

    try:
        # Note: pl.read_database_uri is eager by default in many versions,
        # but we want to return a LazyFrame.
        df = pl.read_database_uri(query=query, uri=uri)
        return df.lazy()
    except ImportError as e:
        if "connectorx" in str(e):
            raise DataIngestError(
                "Database support requires the 'connectorx' library. "
                "Please install it with: pip install 'quivra[db]'"
            ) from e
        raise
    except Exception as e:
        raise DataIngestError(f"Database read failed: {e}") from e
