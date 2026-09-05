from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

_PATTERN = re.compile(r"(^|\s)#\s*(TODO|FIXME)\b")


def _tracked_python_files() -> list[str]:
    """Every tracked `.py` file, for the no-argument case.

    pre-commit passes the changed files explicitly, so this path exists only
    for the invocation `CONTRIBUTING.md` documents:

        python tools/check_todos.py

    With no arguments that used to iterate `argv[1:]`, find nothing, and exit
    0 - so the documented check reported success against a tree containing any
    number of TODOs. Every other command in that same block operates on the
    whole tree (`ruff check .`, `mypy src/`, `pytest tests/`); this one only
    looked like it did.
    """
    try:
        completed = subprocess.run(
            ["git", "ls-files", "*.py"],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        # Not a git checkout, or git is unavailable. Say so rather than
        # reporting a clean tree we never looked at.
        print(
            "check_todos: no files given and `git ls-files` is unavailable; "
            "pass the files to check explicitly.",
            file=sys.stderr,
        )
        return []
    return [line for line in completed.stdout.splitlines() if line]


def main(argv: list[str]) -> int:
    targets = argv[1:]
    if not targets:
        targets = _tracked_python_files()
        if not targets:
            return 1

    explicit = bool(argv[1:])
    failures: list[str] = []
    absent: list[str] = []
    undecodable: list[str] = []
    for raw in targets:
        path = Path(raw)
        if path.is_dir():
            continue
        if not path.exists():
            # Named and missing. `git ls-files` cannot produce this, so it
            # means a caller asked for something that is not there -- a stale
            # pre-commit path, or a typo. Reporting clean would answer a
            # question nobody asked.
            absent.append(raw)
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Not source text, so skipping is right -- but silently skipping
            # is not. The `git ls-files` branch above already says so when it
            # cannot look; these two paths did not, and a checker that cannot
            # tell "found nothing" from "could not look" reports a clean tree
            # when it failed to read one.
            undecodable.append(raw)
            continue

        for idx, line in enumerate(text.splitlines(), start=1):
            if _PATTERN.search(line):
                failures.append(f"{path}:{idx}: {line.strip()}")

    if undecodable:
        print(
            f"check_todos: {len(undecodable)} file(s) are not UTF-8 and were "
            f"not examined: {', '.join(sorted(undecodable))}",
            file=sys.stderr,
        )

    if absent:
        print(
            f"check_todos: {len(absent)} named file(s) do not exist and were "
            f"not examined: {', '.join(sorted(absent))}",
            file=sys.stderr,
        )

    if failures:
        print(
            "Found TODO/FIXME comments (please remove before committing):",
            file=sys.stderr,
        )
        print("\n".join(failures), file=sys.stderr)
        return 1

    # A caller who named a file that is not there gets a nonzero status: they
    # asked for it to be checked and it was not. A tree scan that skipped some
    # bytes it could not decode is reported and does not fail, because those
    # are not source files and the scan did its job on the ones that are.
    return 1 if (absent and explicit) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
