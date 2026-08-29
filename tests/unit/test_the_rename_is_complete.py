"""The old project name must not survive anywhere but the record of the rename.

Renaming a project is a mechanical edit over hundreds of files, and the ways it
goes wrong are quiet. One occurrence in this repo became
`https://github.com/lydite/lydite` - the right shape, the wrong owner, and a
real organisation at the other end - sitting in the header that `lydite init`
writes into every scaffolded config.

The remaining risk is the opposite direction: an old name left behind in an
entry-point group, an environment variable or a cache path, where it would
simply stop being found rather than fail loudly.

`CHANGELOG.md` is the one file that must still say it, because it documents
the change.
"""

import pathlib
import re
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

OLD_NAME = "quivra"

#: The rename entry names every surface that moved, so it is the one place the
#: old name belongs.
DOCUMENTED_HISTORY = {"CHANGELOG.md"}


def _tracked_files_mentioning(name: str) -> set[str]:
    listing = subprocess.run(
        ["git", "grep", "-lIi", name],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    return {line for line in listing.stdout.splitlines() if line}


def test_only_the_changelog_still_names_the_old_project():
    stray = sorted(_tracked_files_mentioning(OLD_NAME) - DOCUMENTED_HISTORY)
    assert stray == [], (
        f"the previous project name survives in: {stray}. An entry-point group, "
        f"environment variable or cache path left behind stops being found "
        f"rather than failing."
    )


def test_the_changelog_actually_documents_the_rename():
    """Guard: the allowance above must cover a real record, not an oversight.

    If the entry were deleted, the test above would keep passing while the
    rename went undocumented.
    """
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text()
    assert re.search(r"renamed to Lydite", changelog, re.IGNORECASE)
    # The table naming each moved surface is the substance of the entry.
    for surface in ("entry-point", "Environment variables", "Schema cache"):
        assert surface in changelog, f"the rename entry no longer names {surface}"


def test_the_search_is_working():
    """`git grep` returning nothing would make the first test vacuous."""
    assert _tracked_files_mentioning("lydite"), "the search found no files at all"
