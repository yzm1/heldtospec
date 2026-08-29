"""Every architecture decision this repo ships must be findable.

`docs/ADR/index.md` is the entry point a reader uses to understand why the
project is built the way it is. It listed 19 of the 34 records - the other
fifteen existed on disk, reachable only by listing the directory, including
whole subjects like the plugin architecture, the backward-compatibility policy
and the dbt integration.

Two records also shared the number 0001: `0001-use-polars.md`, which the index
named and which other documents cite, and an unlisted second one. "ADR-0001"
therefore did not identify a document. The unreferenced one was renumbered.

The index is prose grouped into themed sections, so this does not try to
generate it. It only insists that the set of records and the set of links stay
equal, which is the part that silently rots.

Not asserted: that a heading repeats its own file number. Three records do not
(`0001-use-polars.md`, `0002-yaml-configuration.md`, `0024-file-formats.md`),
so a test for it would be a convention invented here and imposed on files that
predate it, rather than a rule the project chose.
"""

import pathlib
import re

ADR_DIR = pathlib.Path(__file__).resolve().parents[2] / "docs" / "ADR"
INDEX = ADR_DIR / "index.md"

#: The template is a form to copy, not a decision, so it is not indexed.
NOT_A_RECORD = {"index.md", "0000-template.md"}


def _records() -> set[str]:
    return {p.name for p in ADR_DIR.glob("*.md")} - NOT_A_RECORD


def _linked() -> set[str]:
    return set(re.findall(r"\(([0-9a-z][0-9a-z-]*\.md)\)", INDEX.read_text()))


def test_every_record_is_linked_from_the_index():
    unlisted = sorted(_records() - _linked())
    assert unlisted == [], f"present in docs/ADR but absent from index.md: {unlisted}"


def test_the_index_does_not_link_a_record_that_is_gone():
    """A dead link is worse than a missing one: it looks like it works."""
    dangling = sorted(name for name in _linked() if not (ADR_DIR / name).exists())
    assert dangling == [], f"index.md links files that do not exist: {dangling}"


def test_the_check_is_not_vacuous():
    """If the glob or the link pattern ever stops matching, the two tests above
    both pass on empty sets and prove nothing."""
    assert len(_records()) > 20
    assert len(_linked()) >= len(_records())


def test_no_two_records_claim_the_same_number():
    """`ADR-0001` has to identify one document.

    Other files cite records by number, so a collision makes those citations
    ambiguous rather than merely untidy.
    """
    numbered = [name for name in _records() if name[:4].isdigit()]
    by_number: dict[str, list[str]] = {}
    for name in numbered:
        by_number.setdefault(name[:4], []).append(name)

    collisions = {n: sorted(v) for n, v in by_number.items() if len(v) > 1}
    assert collisions == {}, f"duplicate ADR numbers: {collisions}"
