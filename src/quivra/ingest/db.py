import polars as pl

from ..errors import DataIngestError


def _read_database(uri: str, query: str) -> pl.LazyFrame:
    """Reads data from a database using a URI and query."""
    try:
        # Note: pl.read_database_uri is eager by default in many versions,
        # but we want to return a LazyFrame.
        df = pl.read_database_uri(query=query, uri=uri)
        return df.lazy()
    except Exception as e:
        raise DataIngestError(f"Database read failed: {e}") from e
