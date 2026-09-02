"""Every markdown table must actually render as a table.

A GitHub-flavoured table is a header, a separator, then rows. Anything
inserted between the header and a row -- a blank line, a paragraph, a
blockquote, an HTML comment -- ends the table there, and the rows below it
render as literal text with visible pipes. `mkdocs build --strict` does not
notice: the page builds, and the warnings it escalates are about links and
navigation, not block structure.

Three tables in this repository had been split that way, and the reference
pages are exactly where it hurts most:

* `ENV_REFERENCE.md` -- an authoring note placed between the first row and the
  rest left 15 environment variables rendering as raw pipes.
* `CONFIG_REFERENCE.md` -- the `FileSource` table was split twice, by a
  `#### How a relative path is resolved` section and by a Security Warning
  blockquote, so 10 of its 12 fields did not render.
* `CONFIG_REFERENCE.md` -- the `DatabaseSource` table was split by the same
  kind of blockquote, orphaning 5 more.

Checked at the source rather than in the built site so the failure names a
file and a line an author can go to.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")


def _tracked_markdown() -> list[str]:
    listing = subprocess.run(
        ["git", "ls-files", "*.md"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(line for line in listing.stdout.split() if line)


def _orphaned_rows(path: Path) -> list[tuple[int, str]]:
    """Runs of table rows that are not preceded by a header and separator."""
    lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    orphans: list[tuple[int, str]] = []
    inside_fence = False
    index = 0
    while index < len(lines):
        if lines[index].lstrip().startswith("```"):
            inside_fence = not inside_fence
        if not inside_fence and lines[index].startswith("|"):
            start = index
            while index < len(lines) and lines[index].startswith("|"):
                index += 1
            run = lines[start:index]
            if len(run) < 2 or not SEPARATOR.match(run[1].strip()):
                orphans.append((start + 1, run[0][:70]))
            continue
        index += 1
    return orphans


def test_there_is_markdown_to_check():
    """An empty listing would make the check below vacuous."""
    assert len(_tracked_markdown()) >= 50


def test_no_table_row_is_separated_from_its_header():
    failures = []
    for relative in _tracked_markdown():
        for line_number, first_row in _orphaned_rows(REPO_ROOT / relative):
            failures.append(f"{relative}:{line_number}: {first_row}")

    assert not failures, (
        "These rows are not attached to a header, so they render as literal "
        "text with visible pipes. Something between the header and the row -- "
        "a blank line, a paragraph, a blockquote, an HTML comment -- ended the "
        "table early:\n" + "\n".join(failures)
    )
