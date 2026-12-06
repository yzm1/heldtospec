"""A missing optional dependency must name the extra that provides it.

Verified from a clean install of the built wheel, which is the only way to
see what a user sees. The good cases read like this:

    Failed to load Excel file '...'. Missing dependencies.
    Please install with 'pip install heldtospec[excel]'.

    DuckDB support requires the 'duckdb' package.
    Install with: pip install heldtospec[duckdb]

The bad case is a bare `ModuleNotFoundError: No module named 'openpyxl'`,
which tells a user the name of a library they have never heard of and nothing
about the extra that installs it.

Every extra that pulls in a real dependency has such a hint today. This holds
that as the codebase grows, because the failure is invisible until someone
without that extra installed tries the feature -- which is never a
contributor, and always a user.
"""

import pathlib
import re

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    import tomli as tomllib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "src" / "heldtospec"

#: Not dependency groups of their own. `all` and `cloud` are bundles of other
#: extras, and `dev`/`docs` are for working on HeldToSpec rather than using it. A
#: user missing `s3fs` should be told `heldtospec[s3]`, which is the precise
#: answer, not `heldtospec[cloud]`, which over-installs.
AGGREGATE_OR_INTERNAL = {"all", "cloud", "dev", "docs"}


def _declared_extras() -> set[str]:
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    return set(config["project"]["optional-dependencies"]) - AGGREGATE_OR_INTERNAL


def _hinted_extras() -> set[str]:
    """Extras named in an install hint anywhere in the source.

    The character class includes digits, which the first version of this
    sweep omitted -- so `heldtospec[s3]` did not match and `s3` was reported as
    missing a hint it has had all along. Worth the note: a sweep that is
    wrong in the permissive direction is merely noise, and one that is wrong
    in the strict direction sends someone to fix working code.
    """
    found: set[str] = set()
    for path in SRC.rglob("*.py"):
        for group in re.findall(
            r"heldtospec\[([a-z0-9,\s]+)\]", path.read_text(encoding="utf-8")
        ):
            found |= {name.strip() for name in group.split(",")}
    return found


def test_there_are_extras_to_check():
    """Guard: an empty set would make the sweep below pass vacuously."""
    assert len(_declared_extras()) >= 10


@pytest.mark.parametrize("extra", sorted(_declared_extras()))
def test_the_extra_is_named_in_an_install_hint(extra: str):
    assert extra in _hinted_extras(), (
        f"nothing in src/ tells a user to run `pip install heldtospec[{extra}]`. "
        "Without that, the feature fails with a bare ModuleNotFoundError "
        "naming a library they have no reason to recognise. The failure only "
        "appears to someone who has not installed the extra, which is never a "
        "contributor and always a user."
    )


def test_an_aggregate_extra_is_not_expected_to_have_one():
    """`cloud` bundles `s3`, `gcs` and `azure`; the precise hint is better."""
    config = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    cloud = config["project"]["optional-dependencies"]["cloud"]

    assert all(entry.startswith("heldtospec[") for entry in cloud), (
        "`cloud` now pulls in a dependency directly rather than bundling other "
        "extras, so it needs an install hint like the rest and should come out "
        "of AGGREGATE_OR_INTERNAL"
    )
