"""One name, one meaning, one module.

`STRING_DTYPES` was defined in two modules with different values --
`(String, Utf8, Categorical)` in `metrics/string_checks.py` and `(String,
Utf8)` in `metrics/validity/strings.py` -- and the gap between them was a
real defect: on a Categorical column half the text metrics returned
`value=None` and the other half failed the run with exit 4, because listing
the dtype without casting let it past the guard and into Polars' `.str`,
which refuses it.

Nothing could have caught that by reading either module. Each was internally
coherent; only the pair was wrong. So this sweeps for the *shape* -- one
constant name carrying two meanings -- rather than for any particular
constant.

Two rules, in order of severity:

**A name defined in two modules with different values.** This is the
`STRING_DTYPES` case, and it is the one that hides a disagreement. A reader
who greps for the name finds two answers and no way to tell which one their
code path uses.

**A name defined in two modules with the same value.** Not wrong today, and
that is exactly the problem: two copies that agree are one edit away from
two copies that do not, and nothing fails in between. `CACHE_SIZE` was in
this state -- `ingest/loaders.py` re-read `HELDTOSPEC_FILE_CACHE_SIZE` into a
constant that no module imported and nothing referenced, while every real
consumer took it from `ingest/cache.py`. The dead copy is gone.

Both rules take an allowlist, because a shared name is sometimes correct.
Each entry names its reason; an entry without one is an entry nobody will
dare remove.
"""

from __future__ import annotations

import ast
import collections
import pathlib

SOURCE_ROOT = pathlib.Path(__file__).resolve().parents[2] / "src" / "heldtospec"

#: Names that mean something different in each module *by design*.
DIFFERENT_BY_DESIGN = {
    # A registry's entry-point group names that registry: 'heldtospec.hooks'
    # against 'heldtospec.scopes'. Sharing one value would merge the two
    # plugin namespaces, which is the bug rather than the fix.
    "ENTRY_POINT_GROUP",
}

#: Names duplicated with the same value, where separate state is the point.
SEPARATE_BY_DESIGN = {
    # Each registry needs its own "have I loaded plugins yet" flag. One
    # shared flag would let whichever registry loaded first mark the other
    # as done.
    "_PLUGINS_LOADED",
}


def _module_level_constants() -> dict[str, list[tuple[str, str]]]:
    """Every module-level `UPPERCASE = ...`, by name.

    Reads the assignment's source rather than evaluating it: importing every
    module to compare values would run their import side effects, and a
    constant built from an environment variable would compare equal in this
    process while differing in another.
    """
    found: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    for path in sorted(SOURCE_ROOT.rglob("*.py")):
        if "templates" in path.parts:
            continue  # scaffolding copied out to users, not this package
        try:
            tree = ast.parse(path.read_text())
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in tree.body:
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            else:
                continue
            for target in targets:
                name = getattr(target, "id", "")
                if name.isupper() and len(name) > 3 and node.value is not None:
                    found[name].append(
                        (
                            path.relative_to(SOURCE_ROOT).as_posix(),
                            ast.unparse(node.value),
                        )
                    )
    return found


CONSTANTS = _module_level_constants()


def test_the_sweep_found_something_to_sweep():
    """Non-vacuity. A parser that silently returned nothing would satisfy
    both rules below, and this file would report a clean tree forever."""
    assert len(CONSTANTS) > 100
    assert "TEXT_DTYPES" in CONSTANTS


def test_no_name_carries_two_different_meanings():
    """The STRING_DTYPES shape: same name, two modules, two values."""
    offenders = {
        name: entries
        for name, entries in CONSTANTS.items()
        if name not in DIFFERENT_BY_DESIGN and len({value for _, value in entries}) > 1
    }

    assert not offenders, (
        "these constants are defined in more than one module with different "
        f"values, so a reader cannot tell which applies: {offenders}"
    )


def test_no_name_is_duplicated_even_where_the_copies_agree():
    """Two copies that agree are one edit from two copies that do not, and
    nothing fails in between."""
    offenders = {
        name: [module for module, _ in entries]
        for name, entries in CONSTANTS.items()
        if name not in DIFFERENT_BY_DESIGN
        and name not in SEPARATE_BY_DESIGN
        and len({module for module, _ in entries}) > 1
    }

    assert not offenders, (
        "these constants are defined in more than one module; give them one "
        f"home and import it: {offenders}"
    )


def test_the_text_dtypes_constant_has_exactly_one_home():
    """The specific regression this file exists for. Neither text-metric
    module names its own dtype list any more -- not even as an alias, which
    is a name a later edit can quietly reassign.

    Answered from the parse rather than by importing the modules: importing
    `heldtospec.metrics` runs plugin discovery, which cost this file eighty
    seconds for a fact already sitting in `CONSTANTS`. It is also the
    stronger claim, since it covers every module rather than the two named
    here."""
    assert CONSTANTS["TEXT_DTYPES"] == [
        ("metrics/text_columns.py", "(pl.String, pl.Utf8, pl.Categorical, pl.Enum)")
    ]
    assert "STRING_DTYPES" not in CONSTANTS


def test_every_allowlisted_name_is_actually_duplicated():
    """An allowlist that outlives its reason is a rule with a hole in it. If
    a name stops being defined twice, its entry has to go."""
    for name in DIFFERENT_BY_DESIGN | SEPARATE_BY_DESIGN:
        assert len(CONSTANTS.get(name, [])) > 1, (
            f"'{name}' is allowlisted but no longer defined in two modules; "
            "remove the entry"
        )
