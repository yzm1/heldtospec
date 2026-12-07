"""Report mutation scores that no longer describe the tree.

A recorded mutation score is a photograph. It is true of the module and the
test paths it was measured against, on the day it was taken. Change either and
the number stays in `mutation-baseline.json` saying something it no longer
knows. This tool cannot re-run mutation -- that costs hours -- so it does what
a freshness check can afford to do: hash the inputs and say which recorded
scores are no longer about the code in front of you.

    baseline entry  =  module + reach + a hash of every one of those files

An entry whose hashes all match still describes the tree. An entry where any
hash has moved describes something else, and the honest report is "unknown",
not "passing".

Two failure states, kept apart on purpose, because a checker that cannot tell
"found nothing" from "could not look" reports a clean tree when it has failed
to read one:

    stale        the module or its reach changed since the score was taken
    unreadable   a recorded path is gone, so the entry cannot be evaluated

Exit status is 1 when anything is stale or unreadable. `--list` prints every
entry and its state, so the report enumerates rather than answering yes or no.

Re-measure an entry with:

    python tools/mutate.py <module> <its reach...> --record

Record **last**. An entry goes stale the moment any file in its reach changes,
including the test file you are about to add an argued-survivor note to -- so
recording before the last edit lands means re-running.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BASELINE = REPO_ROOT / "mutation-baseline.json"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_baseline() -> list[dict]:
    if not BASELINE.exists():
        return []
    entries: list[dict] = json.loads(BASELINE.read_text(encoding="utf-8"))
    return entries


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

    if arguments.list:
        for state in ("current", "stale", "unreadable"):
            for entry, paths in sorted(by_state[state], key=lambda x: x[0]["module"]):
                score = f"{entry['killed']}/{entry['mutants']}"
                detail = f"  ({', '.join(paths)})" if paths else ""
                print(f"{state:<10} {score:>8}  {entry['module']}{detail}")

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

    print(
        f"{len(by_state['current'])} current, {len(by_state['stale'])} stale, "
        f"{len(by_state['unreadable'])} unreadable"
    )

    return 1 if by_state["stale"] or by_state["unreadable"] else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
