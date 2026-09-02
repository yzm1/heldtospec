from unittest.mock import patch

import polars as pl
import pytest

from heldtospec.config import DatabaseSource
from heldtospec.errors import DataIngestError
from heldtospec.ingest import load_source
from heldtospec.ingest.db import _read_database, _validate_db_uri


def test_validate_db_uri_success():
    """Test _validate_db_uri with valid schemes."""
    valid_uris = [
        "postgres://user:pass@host/db",
        "postgresql://user:pass@host/db",
        "mysql://user:pass@host/db",
        "sqlite:///:memory:",
        "mssql://host/db",
    ]
    for uri in valid_uris:
        _validate_db_uri(uri)  # Should not raise


def test_validate_db_uri_invalid_format():
    """Test _validate_db_uri with invalid format."""
    with pytest.raises(DataIngestError, match="Must contain '://' separator"):
        _validate_db_uri("invalid_uri_format")


def test_validate_db_uri_unsupported_scheme():
    """Test _validate_db_uri with unsupported scheme."""
    with pytest.raises(DataIngestError, match="Unsupported database scheme: 'mongodb'"):
        _validate_db_uri("mongodb://localhost:27017/db")


def test_read_database_missing_dependency():
    """Test _read_database raises helpful error when connectorx is missing."""
    with patch("polars.read_database_uri", side_effect=ImportError("connectorx")):
        with pytest.raises(
            DataIngestError,
            match=r"Please install it with: pip install 'heldtospec\[db\]'",
        ):
            _read_database("postgres://localhost/db", "SELECT 1")


def test_read_database_success():
    """Test _read_database calls pl.read_database_uri correctly."""
    mock_df = pl.DataFrame({"a": [1, 2], "b": [3, 4]})

    with patch("polars.read_database_uri", return_value=mock_df) as mock_read:
        lf = _read_database(
            "postgres://user:pass@localhost:5432/db", "SELECT * FROM table"
        )

        assert isinstance(lf, pl.LazyFrame)
        # Check if the result matches the mock data
        assert lf.collect().equals(mock_df)

        mock_read.assert_called_once_with(
            query="SELECT * FROM table", uri="postgres://user:pass@localhost:5432/db"
        )


def test_read_database_failure():
    """Test _read_database raises DataIngestError on failure."""
    with patch("polars.read_database_uri", side_effect=Exception("Connection failed")):
        with pytest.raises(
            DataIngestError, match="Database read failed: Connection failed"
        ):
            _read_database("postgres://localhost/db", "SELECT * FROM table")


def test_load_source_database():
    """Test load_source with a DatabaseSource."""
    source = DatabaseSource(
        alias="db_source",
        connection_uri="sqlite:///:memory:",
        query="SELECT * FROM data",
        cols=["a"],
    )

    mock_df = pl.DataFrame({"a": [1, 2], "b": [3, 4]})

    with patch("heldtospec.ingest.plugins._read_database") as mock_read_db:
        mock_read_db.return_value = mock_df.lazy()

        lf = load_source(source)

        assert isinstance(lf, pl.LazyFrame)
        mock_read_db.assert_called_once_with(
            "sqlite:///:memory:",
            "SELECT * FROM data",
            row_filter=None,
            cols=["a"],
        )


def test_load_source_database_rename():
    """Test load_source with DatabaseSource and renaming."""
    source = DatabaseSource(
        alias="db_source",
        connection_uri="sqlite:///:memory:",
        query="SELECT * FROM data",
        rename={"a": "alpha"},
    )

    mock_df = pl.DataFrame({"a": [1, 2]})

    with patch("heldtospec.ingest.plugins._read_database") as mock_read_db:
        mock_read_db.return_value = mock_df.lazy()

        lf = load_source(source)

        res = lf.collect()
        assert "alpha" in res.columns
        assert "a" not in res.columns


# --- Added by the ingest/db.py audit ----------------------------------------
#
# Two problems, both where user config meets SQL.
#
# A malformed connection string was echoed verbatim into the error message -
# and a connection string is exactly where a password lives:
#
#     Invalid database URI: 'postgres:/user:sup3rs3cret@host/db'.
#       Must contain '://' separator.
#
# straight into the log, the CLI error panel and any CI transcript.
# `_mask_credentials` already existed and was used by errors.py and the output
# plugins; ingest was the one place that never reached for it - and its regex
# required `://`, so it would not have masked this case anyway.
#
# And `cols` was pasted into a SELECT unquoted, under a comment reading "simple
# quoting might be needed, but assuming clear names for now":
#
#     SELECT id, x"; DROP TABLE users; -- FROM (SELECT * FROM t) AS _heldtospec_sub


SECRET = "sup3rs3cret"


class TestConnectionStringsDoNotLeak:
    def test_a_malformed_uri_does_not_echo_the_password(self):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.db import _read_database

        with pytest.raises(DataIngestError) as exc:
            _read_database(f"postgres:/user:{SECRET}@host/db", "SELECT 1")
        assert SECRET not in str(exc.value)

    def test_a_uri_with_no_colon_does_not_echo_it(self):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.db import _read_database

        with pytest.raises(DataIngestError) as exc:
            _read_database(SECRET, "SELECT 1")
        assert SECRET not in str(exc.value)

    def test_an_unsupported_scheme_does_not_echo_the_password(self):
        from heldtospec.errors import DataIngestError
        from heldtospec.ingest.db import _read_database

        with pytest.raises(DataIngestError) as exc:
            _read_database(f"mongodb://user:{SECRET}@host/db", "SELECT 1")
        assert SECRET not in str(exc.value)
        assert "mongodb" in str(exc.value)  # still says what was wrong

    def test_the_masker_handles_a_single_slash(self):
        """It required '://', so a hand-typed 'postgres:/...' went unmasked."""
        from heldtospec.errors import _mask_credentials

        assert SECRET not in _mask_credentials(f"postgres:/user:{SECRET}@host/db")
        assert SECRET not in _mask_credentials(f"postgres://user:{SECRET}@host/db")

    def test_the_masker_still_handles_an_at_sign_in_the_password(self):
        """Guarding an earlier fix: the password is matched to the LAST '@'."""
        from heldtospec.errors import _mask_credentials

        assert SECRET not in _mask_credentials(f"mysql://admin:p@ss{SECRET}@host/db")


class TestColumnNamesCannotInjectSql:
    @staticmethod
    def _generated_sql(cols) -> str:
        """Return the SQL that would be executed, without executing it."""
        import contextlib
        import sys
        import types

        captured = {}

        def fake_read_duckdb(path, query=None, **kwargs):
            captured["query"] = query
            raise RuntimeError("stop before execution")

        module = types.ModuleType("heldtospec.ingest.duckdb")
        module.read_duckdb = fake_read_duckdb
        saved = sys.modules.get("heldtospec.ingest.duckdb")
        sys.modules["heldtospec.ingest.duckdb"] = module
        try:
            from heldtospec.ingest.db import _read_database

            # The sentinel RuntimeError from the fake loader means we got as
            # far as executing, which is exactly what we want to observe.
            with contextlib.suppress(RuntimeError):
                _read_database("duckdb:///tmp/x.db", "SELECT * FROM t", cols=cols)
        finally:
            if saved is not None:
                sys.modules["heldtospec.ingest.duckdb"] = saved
            else:
                sys.modules.pop("heldtospec.ingest.duckdb", None)
        return captured.get("query", "")

    def test_a_hostile_column_name_is_refused(self):
        from heldtospec.errors import DataIngestError

        with pytest.raises(DataIngestError, match="plain identifiers"):
            self._generated_sql(["id", 'x"; DROP TABLE users; --'])

    def test_a_name_with_spaces_is_refused(self):
        from heldtospec.errors import DataIngestError

        with pytest.raises(DataIngestError):
            self._generated_sql(["order date"])

    def test_ordinary_names_still_work(self):
        """The risk of the guard is refusing names that were fine."""
        sql = self._generated_sql(["id", "amount_usd", "_private"])
        assert (
            sql
            == "SELECT id, amount_usd, _private FROM (SELECT * FROM t) AS _heldtospec_sub "
        )

    def test_no_sql_is_generated_for_a_refused_name(self):
        """The guard must run before the query is built, not after."""
        from heldtospec.errors import DataIngestError

        with pytest.raises(DataIngestError):
            self._generated_sql(["id", "x; DROP TABLE users"])


def test_every_supported_scheme_is_actually_accepted():
    """`test_validate_db_uri_success` lists five URIs by hand; `SUPPORTED_SCHEMES`
    holds nine. `oracle`, `clickhouse`, `redshift` and `duckdb` were never
    exercised, so a typo or a removal in any of them would not be noticed here.

    The set is the authority, so the URIs are built from it rather than written
    out. The length assertion keeps that from going vacuous: an empty set would
    otherwise make the loop below pass having accepted nothing.
    """
    from heldtospec.ingest.db import SUPPORTED_SCHEMES

    assert len(SUPPORTED_SCHEMES) >= 5, (
        f"SUPPORTED_SCHEMES looks truncated: {sorted(SUPPORTED_SCHEMES)}"
    )
    for scheme in sorted(SUPPORTED_SCHEMES):
        _validate_db_uri(f"{scheme}://user:pass@host/db")  # must not raise


# Deriving the URIs above from `SUPPORTED_SCHEMES` exercises every scheme, but
# it cannot notice one being *removed* - there is simply one fewer to try, and
# the loop still passes. Verified: deleting `duckdb` from the set left both
# tests green. Detecting a removal needs a value the test owns rather than one
# it reads, so the set is pinned here as well.
EXPECTED_SCHEMES = frozenset(
    {
        "clickhouse",
        "duckdb",
        "mssql",
        "mysql",
        "oracle",
        "postgres",
        "postgresql",
        "redshift",
        "sqlite",
    }
)


def test_the_supported_scheme_set_is_the_reviewed_one():
    """Catches a scheme quietly dropped or added. Widening the set is a
    deliberate act - update this and the docs together."""
    from heldtospec.ingest.db import SUPPORTED_SCHEMES

    assert set(SUPPORTED_SCHEMES) == EXPECTED_SCHEMES, {
        "newly accepted": sorted(set(SUPPORTED_SCHEMES) - EXPECTED_SCHEMES),
        "no longer accepted": sorted(EXPECTED_SCHEMES - set(SUPPORTED_SCHEMES)),
    }


def test_the_rejection_message_lists_what_is_accepted():
    """The message is built from the same set the check uses, so it cannot
    advertise a scheme the validator would reject - but nothing pinned that."""
    from heldtospec.ingest.db import SUPPORTED_SCHEMES

    with pytest.raises(DataIngestError) as raised:
        _validate_db_uri("notarealscheme://host/db")
    message = str(raised.value)
    for scheme in SUPPORTED_SCHEMES:
        assert scheme in message, f"{scheme} is accepted but not offered in the error"
