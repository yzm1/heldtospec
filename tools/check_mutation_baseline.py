"""Report mutation scores that no longer describe the tree.

`docs/TESTING_STRATEGY.md` names a mutation score as the exit criterion for
this work, and a score is a photograph. It is true of the module and the test
paths it was measured against, on the day it was taken. Change either and the
number stays on the page saying something it no longer knows.

That is the gap `docs/OBLIGATION_SURVEY.md` records against this repository as
**X1**: the criterion is generated from the code, and nothing re-evaluates it.
This closes the cheap half. It cannot re-run mutation -- that costs hours --
so it does what a freshness check can afford to do, which is exactly the
asymmetry X2 asks for: hash the inputs and say which recorded scores are no
longer about the code in front of you.

    baseline entry  =  module + reach + a hash of every one of those files

An entry whose hashes all match still describes the tree. An entry where any
hash has moved describes something else, and the honest report is "unknown",
not "passing".

Three outcomes, kept apart on purpose, because a checker that cannot tell
"found nothing" from "could not look" reports a clean tree when it has failed
to read one:

    stale        the module or its reach changed since the score was taken
    unreadable   a recorded path is gone, so the entry cannot be evaluated
    unrecorded   a module the strategy names, with no baseline entry at all

Exit status is 1 when anything is stale or unreadable. `--strict` also fails
on unrecorded modules; it is off by default because the baseline starts almost
empty and a gate that is red from the first day gets disabled rather than
fixed. `--list` prints every entry and its state, so the report enumerates
rather than answering yes or no.

Re-measure an entry with:

    python tools/mutate.py <module> <its reach...> --record

Record **last**. An entry goes stale the moment any file in its reach changes,
including the test file you are about to add an argued-survivor note to -- so
recording before the last edit lands means re-running. That has happened twice
while building this, which is the check working and the habit not yet formed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE = REPO_ROOT / "mutation-baseline.json"
STRATEGY = REPO_ROOT / "docs" / "TESTING_STRATEGY.md"

#: A row of the score table: a `killed/total` figure in some cell, and one or
#: more module names in the first.
#:
#: Three tables in that document have a `.py` name in their first cell, and
#: only one of them is a score. Matching the name alone reported the other two
#: as modules with missing baseline entries -- a rule generated, believed, and
#: producing six false findings inside the checker written to make findings
#: visible. Requiring the score fixed that and dropped a real row whose first
#: cell names three modules at once, so the correction produced false
#: *negatives*, which is the worse direction. Neither error was visible from
#: the rule; both were visible from comparing it against the file.
SCORED_ROW = re.compile(
    r"^\|(?P<first>[^|]*)\|(?P<rest>.*\b\d+/\d+\b.*)$", re.MULTILINE
)
MODULE_NAME = re.compile(r"`([a-z_0-9/]+\.py)`")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_baseline() -> list[dict]:
    if not BASELINE.exists():
        return []
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def _modules_the_strategy_claims() -> set[str]:
    """Modules named in the strategy's score table.

    Read from the prose because the prose is what a reader trusts. A module
    with a score on the page and no entry here is one whose number nothing can
    re-derive -- which is a finding, not a formatting detail.
    """
    if not STRATEGY.exists():
        return set()

    claimed: set[str] = set()
    for row in SCORED_ROW.finditer(STRATEGY.read_text(encoding="utf-8")):
        claimed.update(MODULE_NAME.findall(row.group("first")))
    return claimed


DRIVER = REPO_ROOT / "tools" / "mutate.py"


def _state(entry: dict) -> tuple[str, list[str]]:
    """One entry's state, and the paths that put it there.

    The driver counts as an input. A score taken by a version that counted
    expired mutants as killed is wrong while the module and its reach are
    untouched, so hashing those two cannot see it. An entry recorded before
    the instrument changed is therefore stale, which is the honest answer even
    though most such entries will re-measure to the same number.
    """
    recorded_driver = entry.get("driver")
    if recorded_driver is not None and recorded_driver != _digest(DRIVER):
        return "stale", ["tools/mutate.py"]
    if recorded_driver is None:
        return "stale", ["tools/mutate.py (recorded before the driver was hashed)"]
    missing = [
        path for path in entry.get("hashes", {}) if not (REPO_ROOT / path).exists()
    ]
    if missing:
        return "unreadable", missing

    moved = [
        path
        for path, recorded in entry.get("hashes", {}).items()
        if _digest(REPO_ROOT / path) != recorded
    ]
    if moved:
        return "stale", moved
    return "current", []


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Also fail when a module the strategy scores has no baseline entry.",
    )
    parser.add_argument(
        "--list", action="store_true", help="Print every entry and its state."
    )
    arguments = parser.parse_args(argv[1:])

    entries = _load_baseline()
    by_state: dict[str, list[tuple[dict, list[str]]]] = {
        "current": [],
        "stale": [],
        "unreadable": [],
    }
    for entry in entries:
        state, paths = _state(entry)
        by_state[state].append((entry, paths))

    recorded = {entry["module"] for entry in entries}
    unrecorded = sorted(
        module
        for module in _modules_the_strategy_claims()
        if not any(candidate.endswith(module) for candidate in recorded)
    )

    if arguments.list:
        for state in ("current", "stale", "unreadable"):
            for entry, paths in sorted(by_state[state], key=lambda x: x[0]["module"]):
                score = f"{entry['killed']}/{entry['mutants']}"
                detail = f"  ({', '.join(paths)})" if paths else ""
                print(f"{state:<10} {score:>8}  {entry['module']}{detail}")
        for module in unrecorded:
            print(f"{'unrecorded':<10} {'-':>8}  {module}")

    for entry, paths in sorted(by_state["stale"], key=lambda x: x[0]["module"]):
        print(
            f"stale: {entry['module']} scored {entry['killed']}/{entry['mutants']} "
            f"on {entry['measured_at']}, but these have changed since: "
            f"{', '.join(paths)}",
            file=sys.stderr,
        )
    for entry, paths in sorted(by_state["unreadable"], key=lambda x: x[0]["module"]):
        print(
            f"unreadable: {entry['module']} cannot be evaluated -- these "
            f"recorded paths are gone: {', '.join(paths)}",
            file=sys.stderr,
        )

    if unrecorded:
        print(
            f"unrecorded: {len(unrecorded)} module(s) carry a score in "
            f"docs/TESTING_STRATEGY.md with no baseline entry, so nothing can "
            f"re-derive them: {', '.join(unrecorded)}",
            file=sys.stderr if arguments.strict else sys.stdout,
        )

    print(
        f"{len(by_state['current'])} current, {len(by_state['stale'])} stale, "
        f"{len(by_state['unreadable'])} unreadable, {len(unrecorded)} unrecorded"
    )

    failed = bool(by_state["stale"] or by_state["unreadable"])
    if arguments.strict and unrecorded:
        failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
