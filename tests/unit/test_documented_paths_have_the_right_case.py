"""A path written in the wrong case works here and breaks in CI.

This repository is checked out on a case-insensitive filesystem - a 9p mount
from a Windows drive - while CI runs on Linux. So `docs/adr/` resolves on a
maintainer's machine and does not exist on the runner or in a Linux
contributor's clone. `GOVERNANCE.md` told contributors to put decision records
there; the directory is `docs/ADR/`.

Nothing caught it. The markdown link checker only follows `[text](target)`, and
this was an inline code span. The filesystem itself cannot catch it, since it
answers yes to either case.

So the check is against `git ls-files`, which records the case git stored
regardless of what the filesystem tolerates.
"""

import pathlib
import re
import subprocess

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]

#: A backticked token has to look like a path before it is judged: it must
#: contain a separator, and a file or directory of that name must exist under
#: some casing. Prose such as `min:`/`max:` is not a path and is not checked.
PATH_LIKE = re.compile(r"`([A-Za-z0-9_][A-Za-z0-9_./-]*/[A-Za-z0-9_./-]*)`")


def _known_paths() -> set[str]:
    listing = subprocess.run(
        ["git", "ls-files"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.split()
    known = set(listing)
    for entry in listing:
        for parent in pathlib.PurePosixPath(entry).parents:
            if str(parent) != ".":
                known.add(str(parent))
    return known


def test_the_listing_is_populated():
    """Guard: an empty listing would make the sweep below assert nothing."""
    known = _known_paths()
    assert "docs/ADR" in known
    assert len(known) > 100


def test_no_documented_path_differs_only_in_case():
    known = _known_paths()
    by_lower = {path.lower(): path for path in known}

    wrong_case = []
    for markdown in sorted(REPO_ROOT.glob("*.md")) + sorted(
        REPO_ROOT.rglob("docs/**/*.md")
    ):
        relative = markdown.relative_to(REPO_ROOT).as_posix()
        for match in PATH_LIKE.finditer(markdown.read_text(encoding="utf-8")):
            token = match.group(1).rstrip("/")
            if token in known:
                continue
            actual = by_lower.get(token.lower())
            if actual:
                wrong_case.append(f"{relative}: `{token}` should be `{actual}`")

    assert wrong_case == [], (
        "these paths resolve on a case-insensitive filesystem and not on "
        f"Linux: {wrong_case}"
    )


def test_the_check_would_notice_a_wrong_case_path(tmp_path):
    """The sweep only reports a token when a case-variant exists, so prove that
    branch works rather than trusting an empty result."""
    known = _known_paths()
    by_lower = {path.lower(): path for path in known}
    assert "docs/adr" not in known
    assert by_lower.get("docs/adr") == "docs/ADR"
