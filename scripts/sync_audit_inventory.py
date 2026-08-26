#!/usr/bin/env python3
"""Rewrite the inventory figures in `docs/AUDIT_BY_FILE.md` from HEAD.

`test_audit_inventory_matches_the_current_source_tree` counts the tracked
Python files under `src/quivra` and their lines **as committed at HEAD**, then
asserts the audit document states the same numbers. Two figures have to agree:

    ... the current inventory to 252 tracked files (45,181 lines).
    - **Inventory:** 252 tracked Python files under `src/quivra`, 45,181 LOC.

Counting from HEAD rather than the worktree is deliberate - see the comment on
that test - but it makes the order of operations matter: updating the document
*before* committing a source change records the pre-change number, and the gate
fails on the next run. I made that mistake three times in one session, which is
what this script is for.

    $ python scripts/sync_audit_inventory.py         # after committing source
    $ python scripts/sync_audit_inventory.py --check # CI-style, no writes

`--check` exits 1 without writing, so it can run in a hook.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = REPO_ROOT / "docs" / "AUDIT_BY_FILE.md"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def head_inventory() -> tuple[int, int]:
    """Return (tracked file count, line count) exactly as the gate counts them."""
    tracked = sorted(
        path
        for path in _git(
            "ls-files", "src/quivra/*.py", "src/quivra/**/*.py"
        ).splitlines()
        if path
    )
    if not tracked:
        raise SystemExit("no tracked sources found - is this a quivra checkout?")
    committed = _git("show", *(f"HEAD:{path}" for path in tracked))
    return len(tracked), committed.count("\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="report disagreement and exit 1 without writing.",
    )
    args = parser.parse_args()

    files, lines = head_inventory()
    text = DOCUMENT.read_text(encoding="utf-8")

    replacements = (
        (
            re.compile(r"(inventory to )\d+( tracked files \()[\d,]+( lines\))"),
            rf"\g<1>{files}\g<2>{lines:,}\g<3>",
        ),
        (
            re.compile(
                r"(\*\*Inventory:\*\* )\d+"
                r"( tracked Python files under `src/quivra`, )[\d,]+( LOC)"
            ),
            rf"\g<1>{files}\g<2>{lines:,}\g<3>",
        ),
    )

    updated = text
    for pattern, replacement in replacements:
        updated, count = pattern.subn(replacement, updated)
        if count != 1:
            raise SystemExit(
                f"expected exactly one match for {pattern.pattern!r}, found {count}. "
                "The document's wording changed; update this script with it."
            )

    if updated == text:
        print(f"already in sync: {files} files, {lines:,} lines at HEAD")
        return 0
    if args.check:
        print(f"out of sync: HEAD has {files} files, {lines:,} lines", file=sys.stderr)
        print("run: python scripts/sync_audit_inventory.py", file=sys.stderr)
        return 1

    DOCUMENT.write_text(updated, encoding="utf-8")
    print(f"synced to {files} files, {lines:,} lines at HEAD")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
