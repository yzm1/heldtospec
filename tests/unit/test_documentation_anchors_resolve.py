"""A `#fragment` in a documentation link must name a real heading.

`mkdocs build --strict` validates the 49 pages in its navigation. There are
119 tracked markdown files: every README under `examples/`, the orchestration
guides, the plugin template. Those ship in the sdist and are read on GitHub,
where a fragment that matches no heading silently lands the reader at the top
of the page instead of the section they asked for.

Two were already wrong, both in `examples/cross-table/README.md`:
`CONFIG_REFERENCE.md#cross-table-metrics` for a section called "Cross-Table
References", and `FEATURES.md#foreign-key-validation` for a heading that does
not exist under any name -- the subject is documented as "Referential
Integrity".

The slug rule here is GitHub's, which is also what mkdocs' default
`toc` produces for these headings: lowercase, punctuation dropped, spaces to
hyphens. Fragments pointing at anything but a markdown file are left alone.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")


def _tracked_markdown() -> list[str]:
    listing = subprocess.run(
        ["git", "ls-files", "*.md"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(line for line in listing.stdout.split() if line)


def _without_code(text: str) -> str:
    return re.sub(r"```.*?```", "", text, flags=re.DOTALL)


def _slugs(path: Path) -> set[str]:
    found: set[str] = set()
    for line in _without_code(path.read_text(encoding="utf-8", errors="replace")).split(
        "\n"
    ):
        heading = HEADING.match(line)
        if not heading:
            continue
        slug = heading.group(1).lower()
        slug = re.sub(r"[`*_\[\]()]", "", slug)
        slug = re.sub(r"[^\w\s-]", "", slug)
        found.add(re.sub(r"\s+", "-", slug.strip()))
    return found


def test_there_are_anchors_to_check():
    """Guard: a regex that stopped matching would make the check vacuous."""
    counted = 0
    for relative in _tracked_markdown():
        text = _without_code(
            (REPO_ROOT / relative).read_text(encoding="utf-8", errors="replace")
        )
        counted += sum(
            1
            for target in LINK.findall(text)
            if "#" in target and not target.startswith(("http", "mailto:"))
        )

    assert counted >= 50, counted


def test_every_documentation_anchor_names_a_heading():
    known: dict[Path, set[str]] = {}
    failures = []
    for relative in _tracked_markdown():
        source = REPO_ROOT / relative
        text = _without_code(source.read_text(encoding="utf-8", errors="replace"))
        for target in LINK.findall(text):
            if target.startswith(("http", "mailto:", "<")) or "#" not in target:
                continue
            path_part, _, fragment = target.partition("#")
            if not fragment:
                continue
            destination = source if not path_part else (source.parent / path_part)
            if destination.suffix != ".md" or not destination.is_file():
                continue
            resolved = destination.resolve()
            if resolved not in known:
                known[resolved] = _slugs(resolved)
            if fragment.lower() not in known[resolved]:
                failures.append(f"{relative} -> {target}")

    assert not failures, (
        "These fragments match no heading in the file they point at, so the "
        "reader lands at the top of the page instead:\n" + "\n".join(failures)
    )
