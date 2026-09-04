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
import re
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


#: Expressions that are SQL fragments by design, not identifiers. Each is
#: either written by the user deliberately (`query`, `row_filter` -- see the
#: module docstring) or built in-module from names the guard has already
#: passed. Adding a name here is a decision to trust it, so each carries its
#: reason.
DELIBERATE_SQL = {
    # `query` itself is not listed: it never reaches an f-string directly, it
    # reaches one as `valid_query`. The staleness test below caught that.
    "valid_query": "the user's own SQL, semicolon stripped -- the documented "
    "escape hatch for names the guard refuses",
    "base_query": "built from an already-validated table name",
    "select_clause": "', '.join(cols) after cols passed the guard",
    "where_clause": "the WHERE keyword plus `row_filter`",
    "row_filter": "a user-written predicate, trusted the same way as `query`",
}

#: Uppercase because this codebase writes SQL keywords in upper case and
#: English prose in lower case. Matching case-insensitively pulls in every log
#: line that says "loaded from" -- 40 modules of noise that would have to be
#: excluded by hand, which is the failure mode this sweep exists to avoid.
SQL_KEYWORD = re.compile(r"\b(SELECT|INSERT INTO|UPDATE|DELETE FROM|WHERE|FROM)\b")


def _sql_interpolations(tree: ast.AST) -> list[tuple[int, list[str]]]:
    """Every f-string that looks like SQL, with the expressions it splices in."""
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        literal = "".join(
            v.value
            for v in node.values
            if isinstance(v, ast.Constant) and isinstance(v.value, str)
        )
        if not SQL_KEYWORD.search(literal):
            continue
        spliced = [
            ast.unparse(v.value)
            for v in node.values
            if isinstance(v, ast.FormattedValue)
        ]
        if spliced:
            found.append((node.lineno, spliced))
    return found


def _guarded_names(tree: ast.AST) -> set[str]:
    """The expressions this module hands to `validate_sql_identifiers`."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "validate_sql_identifiers"
            and node.args
        ):
            first = node.args[0]
            if isinstance(first, ast.List):
                names.update(ast.unparse(e) for e in first.elts)
            else:
                names.add(ast.unparse(first))
    return names


def _sql_building_modules():
    for path in sorted((REPO_ROOT / "src" / "heldtospec").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        sites = _sql_interpolations(tree)
        if sites:
            yield path, tree, sites


def test_the_sweep_finds_the_modules_that_build_sql():
    """Without this, a broken detector reports success having checked nothing.

    Three modules build SQL today. The number is not the point -- the point is
    that the sweep found any at all, since a regex that matches nothing passes
    every assertion below.
    """
    found = {p.name for p, _, _ in _sql_building_modules()}
    assert found == {"db.py", "duckdb.py", "sqlite.py"}, sorted(found)


def test_every_name_spliced_into_sql_is_guarded_or_deliberate():
    """A guard that stops being called fails silently.

    This used to name the three modules in a literal dict, which meant a
    fourth loader interpolating a table name was not checked by anything --
    the test would keep passing while the hole opened. The set is discovered
    instead, so a new SQL-building module is covered the moment it exists and
    has to declare each name it splices as either validated or deliberately
    trusted.
    """
    unguarded = []
    for path, tree, sites in _sql_building_modules():
        guarded = _guarded_names(tree)
        for lineno, spliced in sites:
            for expression in spliced:
                if expression in DELIBERATE_SQL or expression in guarded:
                    continue
                relative = path.relative_to(REPO_ROOT)
                unguarded.append(f"{relative}:{lineno} splices {expression!r}")

    assert not unguarded, (
        "these expressions reach a SQL string without passing "
        "validate_sql_identifiers: " + "; ".join(unguarded) + ". Either "
        "validate them, or add the name to DELIBERATE_SQL with the reason it "
        "is trusted."
    )


def test_the_deliberate_list_does_not_go_stale():
    """An entry that no longer appears is a trust decision nobody is making."""
    spliced = {
        expression
        for _, _, sites in _sql_building_modules()
        for _, names in sites
        for expression in names
    }
    unused = sorted(set(DELIBERATE_SQL) - spliced)
    assert not unused, f"DELIBERATE_SQL names nothing splices any more: {unused}"
