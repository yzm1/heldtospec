"""The old project name must not survive anywhere but the record of the rename.

Renaming a project is a mechanical edit over hundreds of files, and the ways it
goes wrong are quiet. One occurrence in this repo became
`https://github.com/heldtospec/heldtospec` - the right shape, the wrong owner, and a
real organisation at the other end - sitting in the header that `heldtospec init`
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

OLD_NAMES = ("quivra", "lydite")

#: The rename entry names every surface that moved, so it is the one place the
#: old name belongs.
DOCUMENTED_HISTORY = {"CHANGELOG.md"}


# audit-sweep-exempt: this file names the very string it forbids.
#
# A sweep that forbids a token has to contain it, and so does any test
# documenting the mistake. Such a file marks itself with the token below, so
# the exemption travels with the file and its reason rather than accumulating
# in a list somewhere else. Both sweeps in this repository passed until they
# were committed: `git grep` searches tracked files, so neither could see its
# own source until it was one.
SELF_EXEMPT = "audit-sweep-exempt"


def _marks_itself_exempt(relative_path: str) -> bool:
    try:
        return SELF_EXEMPT in (REPO_ROOT / relative_path).read_text(
            encoding="utf-8", errors="ignore"
        )
    except OSError:  # pragma: no cover - unreadable file
        return False


def _tracked_files_mentioning(name: str) -> set[str]:
    listing = subprocess.run(
        ["git", "grep", "-lIi", name],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    return {
        line
        for line in listing.stdout.splitlines()
        if line and not _marks_itself_exempt(line)
    }


def test_only_the_changelog_still_names_the_old_projects():
    stray = {
        name: sorted(_tracked_files_mentioning(name) - DOCUMENTED_HISTORY)
        for name in OLD_NAMES
    }
    stray = {name: paths for name, paths in stray.items() if paths}
    assert stray == {}, (
        f"a previous project name survives in: {stray}. An entry-point group, "
        f"environment variable or cache path left behind stops being found "
        f"rather than failing."
    )


def test_the_changelog_actually_documents_the_rename():
    """Guard: the allowance above must cover a real record, not an oversight.

    If the entry were deleted, the test above would keep passing while the
    rename went undocumented.
    """
    changelog = (REPO_ROOT / "CHANGELOG.md").read_text()
    assert re.search(r"renamed.*HeldToSpec", changelog, re.IGNORECASE | re.DOTALL)
    for old_name in OLD_NAMES:
        assert re.search(rf"\b{old_name}\b", changelog, re.IGNORECASE)
    # The table naming each moved surface is the substance of the entry.
    for surface in ("entry-point", "Environment variables", "Schema cache"):
        assert surface in changelog, f"the rename entry no longer names {surface}"


def test_the_search_is_working():
    """`git grep` returning nothing would make the first test vacuous."""
    assert _tracked_files_mentioning("heldtospec"), "the search found no files at all"
