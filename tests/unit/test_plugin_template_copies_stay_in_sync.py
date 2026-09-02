"""The plugin scaffold exists twice and nothing kept the copies together.

`heldtospec create-plugin` copies `src/heldtospec/cli/templates/plugin/`;
`examples/plugin-template/` is the same project shown in the repository. Eight
files each, currently identical but for one line, and no test referenced the
examples copy at all - so editing one and forgetting the other would go
unnoticed until a user compared them.

The single intended difference is the documentation link. The repository copy
uses a relative path, which resolves where it sits; the scaffold copy uses an
absolute URL, because it is copied into somebody else's project where a
relative path points at nothing. That is deliberate, so it is named here rather
than smoothed over.
"""

import pathlib

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SHOWN = REPO_ROOT / "examples" / "plugin-template"
SCAFFOLD = REPO_ROOT / "src" / "heldtospec" / "cli" / "templates" / "plugin"

#: Files allowed to differ, with the reason. Anything else must match.
MAY_DIFFER = {
    "README.md": "relative doc link in the repo, absolute URL once copied out",
}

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

    if relative in MAY_DIFFER:
        pytest.skip(f"{relative}: {MAY_DIFFER[relative]}")
    assert shown == scaffold, (
        f"{relative} differs between examples/plugin-template and the "
        f"create-plugin scaffold; change both, or record the reason in MAY_DIFFER"
    )


def test_the_documented_difference_is_still_only_the_link():
    """An allowance that stops being narrow stops being an allowance.

    Without this, `README.md` could drift arbitrarily under cover of the
    exception above.
    """
    shown = (SHOWN / "README.md").read_text(encoding="utf-8").splitlines()
    scaffold = (SCAFFOLD / "README.md").read_text(encoding="utf-8").splitlines()

    assert len(shown) == len(scaffold)
    differing = [
        i for i, (a, b) in enumerate(zip(shown, scaffold, strict=True)) if a != b
    ]
    assert len(differing) == 1, (
        f"README.md now differs on {len(differing)} lines, not just the "
        f"documentation link: lines {differing}"
    )
    assert "PLUGIN_API_VERSIONING.md" in shown[differing[0]]
