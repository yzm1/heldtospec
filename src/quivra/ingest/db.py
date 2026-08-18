import re

import polars as pl

from ..errors import DataIngestError, _mask_credentials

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
    "duckdb",
}


def _validate_db_uri(uri: str) -> None:
    """Validates that the URI scheme is supported."""
    if "://" not in uri:
        # Masked: this branch printed the connection string verbatim, and a
        # connection string is exactly where a password lives -
        #
        #   Invalid database URI: 'postgres:/user:sup3rs3cret@host/db'.
        #     Must contain '://' separator.
        #
        # straight into the log, the CLI error panel, and any CI transcript.
        # `_mask_credentials` already existed and was used by errors.py and the
        # output plugins; ingest was the one place that did not reach for it.
        # Wording kept as it was: `test_validate_db_uri_invalid_format`
        # asserts it, and that test is right - only the credential echo
        # needed to change, not the sentence.
        scheme_hint = uri.split(":", 1)[0] if ":" in uri else None
        subject = (
            f"Invalid database URI for scheme '{scheme_hint}'"
            if scheme_hint
            else "Invalid database URI"
        )
        raise DataIngestError(f"{subject}. Must contain '://' separator.")

    scheme = uri.split("://")[0].lower()
    if scheme not in SUPPORTED_SCHEMES:
        raise DataIngestError(
            f"Unsupported database scheme: '{scheme}'. "
            f"Supported schemes: {', '.join(sorted(SUPPORTED_SCHEMES))}"
        )


#: A column name safe to paste into SQL without dialect-specific quoting.
_PLAIN_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _validate_sql_identifiers(cols: list[str]) -> None:
    """Refuse column names that cannot be interpolated into SQL safely."""
    unsafe = [c for c in cols if not _PLAIN_IDENTIFIER.match(c)]
    if unsafe:
        raise DataIngestError(
            f"Column name(s) cannot be used in a database query: "
            f"{', '.join(repr(c) for c in unsafe)}. Names must be plain "
            f"identifiers (letters, digits and underscores, not starting with "
            f"a digit). Select columns needing other characters in the `query` "
            f"itself."
        )


def _read_database(
    uri: str, query: str, row_filter: str | None = None, cols: list[str] | None = None
) -> pl.LazyFrame:
    """Reads data from a database using a URI and query."""
    _validate_db_uri(uri)

    scheme = uri.split("://")[0].lower()
    is_duckdb = scheme == "duckdb"

    # Wrap query for filtering and projection
    if row_filter or cols:
        # If query ends with semicolon, strip it
        valid_query = query.strip().rstrip(";")

        select_clause = "*"
        if cols:
            # The comment here used to read "simple quoting might be needed,
            # but assuming clear names for now", and the names were pasted in
            # raw. A column named `x"; DROP TABLE users; --` produced:
            #
            #   SELECT id, x"; DROP TABLE users; -- FROM (SELECT * FROM t) AS _quivra_sub
            #
            # Quoting correctly would need dialect awareness - this module
            # supports nine schemes, and MySQL disagrees with the rest about
            # what a quoted identifier looks like - so the safe answer is to
            # refuse anything that is not a plain identifier. A column that
            # genuinely needs spaces or punctuation can be selected in the
            # `query` itself, which the user writes deliberately.
            _validate_sql_identifiers(cols)
            select_clause = ", ".join(cols)

        where_clause = ""
        if row_filter:
            where_clause = f"WHERE {row_filter}"

        query = (
            f"SELECT {select_clause} FROM ({valid_query}) AS _quivra_sub {where_clause}"
        )

    if is_duckdb:
        from .duckdb import read_duckdb

        # Extract path from URI: duckdb://path/to.db -> path/to.db
        # scheme:// -> 3 chars after scheme
        path = uri[len(scheme) + 3 :]
        # Handle absolute paths if 4 slashes: duckdb:////tmp/db -> /tmp/db?
        # Typically: sqlite:///relative and sqlite:////absolute
        # We'll just strip the prefix. If it starts with / it's absolute.
        # But wait, usually sqlite:///foo means foo is in current dir.

        # Simple fix: if scheme://, path is remainder.
        if not path:
            # In-memory if path empty? duckdb:// -> :memory:
            # But duckdb usually uses :memory: explicit string
            path = ":memory:"

        return read_duckdb(path, query=query)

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
        # Driver errors routinely embed the DSN they failed to connect with.
        raise DataIngestError(
            f"Database read failed: {_mask_credentials(str(e))}"
        ) from e
