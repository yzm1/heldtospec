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


def _read_database(uri: str, query: str) -> pl.LazyFrame:
    """Reads data from a database using a URI and query."""
    _validate_db_uri(uri)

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
