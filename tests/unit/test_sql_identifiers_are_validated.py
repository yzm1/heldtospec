"""Names interpolated into SQL must be refused unless they are identifiers.

`validate_sql_identifiers` is the guard between user config and a SQL string.
Its own docstring records what it was written for -- `table` and `cols` were
pasted in unquoted, producing:

    SELECT * FROM t"; DROP TABLE users; --
    SELECT id, x"; DROP TABLE users; -- FROM (SELECT * FROM t) AS _heldtospec_sub

It had no test. A guard against injection, with a recorded past defect,
verified by nothing.

Quoting properly would need dialect awareness -- `ingest/db.py` supports nine
schemes and MySQL disagrees with the rest about quoted identifiers -- so the
design refuses anything that is not a plain identifier. That is the contract
asserted here, along with the three call sites still calling it, because a
guard that stops being called fails silently.

What this does *not* claim: `query` and `row_filter` are SQL fragments the
user writes deliberately, and `row_filter` is interpolated into a WHERE
clause as given. `SECURITY.md` puts that in scope by design -- "a HeldToSpec
configuration is executable input, not inert data" -- and `PERFORMANCE.md`
says to treat both as trusted configuration. The roadmap previously claimed
"no query built by string concatenation", which was not true; the accurate
claim is that the *identifiers* are validated and the *fragments* are trusted.
"""

import ast
from pathlib import Path

import pytest

from heldtospec.errors import DataIngestError
from heldtospec.ingest.utils import validate_sql_identifiers

REPO_ROOT = Path(__file__).resolve().parents[2]

INJECTIONS = [
    'x"; DROP TABLE users; --',
    "x'; DROP TABLE users; --",
    "col; DELETE FROM t",
    "a b",
    "col-1",
    "1abc",
    "",
    "*",
    "col)",
    "col UNION SELECT password FROM users",
]


@pytest.mark.parametrize("name", INJECTIONS)
def test_a_name_that_is_not_an_identifier_is_refused(name):
    with pytest.raises(DataIngestError):
        validate_sql_identifiers([name], kind="column")


@pytest.mark.parametrize("name", ["id", "ok_col", "_leading", "a1", "Mixed_Case"])
def test_a_plain_identifier_is_accepted(name):
    validate_sql_identifiers([name], kind="column")


def test_one_bad_name_among_good_ones_is_still_refused():
    """The check is over the whole list, not the first entry."""
    with pytest.raises(DataIngestError):
        validate_sql_identifiers(["id", "name", 'x"; DROP TABLE users; --'])


def test_a_qualified_name_is_only_accepted_where_it_is_allowed():
    """Tables may be `schema.table`; columns may not be anything of the sort."""
    validate_sql_identifiers(["public.orders"], kind="table", allow_qualified=True)

    with pytest.raises(DataIngestError):
        validate_sql_identifiers(["public.orders"], kind="column")


def test_a_qualified_name_still_refuses_more_than_one_dot():
    with pytest.raises(DataIngestError):
        validate_sql_identifiers(["a.b.c"], kind="table", allow_qualified=True)


def test_the_error_names_the_offending_value_and_the_shape_required():
    """A refusal the user cannot act on gets worked around, not fixed."""
    with pytest.raises(DataIngestError) as excinfo:
        validate_sql_identifiers(["bad name"], kind="column")

    message = str(excinfo.value)
    assert "bad name" in message
    assert "underscores" in message


def test_every_place_that_interpolates_a_name_calls_the_guard():
    """A guard that stops being called fails silently.

    Checked structurally rather than by grep: each of these modules builds a
    SQL string from config-supplied names, and each must run them through
    `validate_sql_identifiers` first.
    """
    callers = {
        "ingest/db.py": "cols",
        "ingest/duckdb.py": "table",
        "ingest/sqlite.py": "table",
    }

    for relative, subject in callers.items():
        source = (REPO_ROOT / "src" / "heldtospec" / relative).read_text(
            encoding="utf-8"
        )
        tree = ast.parse(source)
        called = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "validate_sql_identifiers"
            for node in ast.walk(tree)
        )
        assert called, (
            f"{relative} interpolates a config-supplied {subject} into SQL and "
            "no longer calls validate_sql_identifiers"
        )
