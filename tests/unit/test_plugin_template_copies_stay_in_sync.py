"""The plugin scaffold exists twice and nothing kept the copies together.

`heldtospec create-plugin` copies `src/heldtospec/cli/templates/plugin/`;
`examples/plugin-template/` is the same project shown in the repository. No
test referenced the examples copy at all, so editing one and forgetting the
other would go unnoticed until a user compared them.

The copies are now byte-identical. The README's documentation link used to be
relative in the repository copy; it is absolute in both, because the scaffold
is copied into somebody else's project where a relative path points at
nothing, and an absolute link works in the repository too. Boundver enforces
the same rule (`vendored_copies` on the `plugin-template` component); this test
names the differing file, which the lock check does not.
"""

import pathlib

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SHOWN = REPO_ROOT / "examples" / "plugin-template"
SCAFFOLD = REPO_ROOT / "src" / "heldtospec" / "cli" / "templates" / "plugin"

IGNORED_DIRS = {"__pycache__", "build", ".egg-info"}


def _tracked_files(root: pathlib.Path) -> dict[str, pathlib.Path]:
    found = {}
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        parts = set(path.relative_to(root).parts)
        if parts & IGNORED_DIRS or any(p.endswith(".egg-info") for p in parts):
            continue
        found[path.relative_to(root).as_posix()] = path
    return found


def test_both_copies_exist():
    """Guard: a missing directory would make every comparison below vacuous."""
    assert _tracked_files(SHOWN), f"no files under {SHOWN}"
    assert len(_tracked_files(SHOWN)) >= 6


def test_the_same_files_are_present_in_both():
    shown, scaffold = set(_tracked_files(SHOWN)), set(_tracked_files(SCAFFOLD))
    assert shown == scaffold, {
        "only in examples/plugin-template": sorted(shown - scaffold),
        "only in the create-plugin scaffold": sorted(scaffold - shown),
    }


@pytest.mark.parametrize("relative", sorted(_tracked_files(SHOWN)))
def test_the_file_matches_unless_it_is_allowed_to_differ(relative):
    shown = (SHOWN / relative).read_text(encoding="utf-8")
    scaffold = (SCAFFOLD / relative).read_text(encoding="utf-8")

    assert shown == scaffold, (
        f"{relative} differs between examples/plugin-template and the "
        "create-plugin scaffold; change both"
    )
