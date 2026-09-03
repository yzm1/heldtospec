#!/usr/bin/env python3
"""Operator-level mutation testing, run in parallel across worktree copies.

Mutation testing answers the question coverage cannot: not "did a test execute
this line" but "would a test notice if this line were wrong". `mutmut` is
configured in `pyproject.toml` for `redaction.py`; this runs the same idea over
any module with an explicit test selection, which is what makes it fast enough
to use while working.

Speed is the whole design. A fresh `pytest` per mutant re-imports polars, which
dominates: 149 mutants against five files took roughly twelve minutes serially.
Each worker gets its own copy of the tracked tree so mutants cannot collide,
and the copies are made once.

    python tools/mutate.py src/heldtospec/metrics/basic_stats.py tests/property

Prints a score and every survivor with its line, so a survivor can be killed or
argued equivalent -- `[tool.mutmut]` in `pyproject.toml` is the worked example
of writing that argument down.
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

#: Each swap is (pattern, replacement). The lookarounds keep `+=` and `->`
#: intact: mutating those is a syntax error, not a behaviour change.
SWAPS: list[tuple[str, str]] = [
    (r"(?<![<>=!+\-*/])\+(?!=)", "-"),
    (r"(?<![<>=!+\-*/])-(?!=|>)", "+"),
    (r"(?<![<>=!*/])\*(?!=|\*)", "/"),
    (r"(?<![<>=!*/])/(?!=|/)", "*"),
    (r"(?<![<>=!])<=", "<"),
    (r"(?<![<>=!])>=", ">"),
    (r"(?<![<>=!])<(?!=)", "<="),
    (r"(?<![<>=!])>(?!=)", ">="),
    (r"(?<![<>=!])==", "!="),
    (r"!=", "=="),
    (r"\band\b", "or"),
    (r"\bor\b", "and"),
    (r"\bnot\b ", ""),
]


def _mutable_positions(source: str) -> list[tuple[int, int, str]]:
    """Every mutable operator outside comments and docstrings.

    Blanked rather than removed so the offsets still index into the original.
    """
    masked = re.sub(r'""".*?"""', lambda m: " " * len(m.group(0)), source, flags=re.S)
    masked = re.sub(r"'''.*?'''", lambda m: " " * len(m.group(0)), masked, flags=re.S)
    masked = re.sub(r"#[^\n]*", lambda m: " " * len(m.group(0)), masked)
    found = []
    for pattern, replacement in SWAPS:
        for match in re.finditer(pattern, masked):
            found.append((match.start(), match.end(), replacement))
    return sorted(found)


def _make_worktrees(root: Path, scratch: Path, count: int) -> list[Path]:
    """One copy of the tracked tree per worker, made once."""
    # `ls-tree HEAD`, not `ls-files`. `ls-files` reads the index, and this
    # repository is worked on through a private `GIT_INDEX_FILE` so that two
    # sessions sharing one checkout cannot stage over each other -- which
    # leaves the default index behind HEAD. Copying from it silently produced
    # trees missing every recently added test, and pytest then failed to
    # collect for every mutant, scoring a perfect and meaningless 100%.
    listing = subprocess.run(
        ["git", "ls-tree", "-r", "HEAD", "--name-only", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    names = [entry.decode() for entry in listing.stdout.split(b"\0") if entry]
    trees = []
    for index in range(count):
        tree = scratch / f"w{index}"
        if tree.exists():
            shutil.rmtree(tree)
        for name in names:
            source = root / name
            if not source.is_file():
                continue
            target = tree / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        trees.append(tree)
    return trees


_STATE: dict[str, object] = {}


def _init(trees, target: str, tests: list[str], source: str) -> None:
    # Each worker claims one tree from the queue, so two mutants never write
    # the same file. Reading a slot from the environment does not work here:
    # every worker inherits the same environment and would claim tree zero.
    _STATE["tree"] = Path(trees.get())
    _STATE["target"] = target
    _STATE["tests"] = tests
    _STATE["source"] = source


def _run_one(job: tuple[int, int, int, str]) -> tuple[int, bool, int, str, str]:
    index, start, end, replacement = job
    tree = Path(str(_STATE["tree"]))
    source = str(_STATE["source"])
    target = tree / str(_STATE["target"])
    original = target.read_text(encoding="utf-8")
    target.write_text(source[:start] + replacement + source[end:], encoding="utf-8")
    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                *_STATE["tests"],
                "-x",
                "-q",
                "-p",
                "no:randomly",
                "--no-header",
                "-p",
                "no:cacheprovider",
            ],
            cwd=str(tree),
            capture_output=True,
            text=True,
            timeout=300,
        )
        died = completed.returncode != 0
    except subprocess.TimeoutExpired:
        died = True  # a hang is a detected change
    finally:
        target.write_text(original, encoding="utf-8")
    line = source[:start].count("\n") + 1
    return index, died, line, source[start:end].strip(), replacement


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Module to mutate, relative to the repo root")
    parser.add_argument("tests", nargs="+", help="Test paths the mutants must survive")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))
    parser.add_argument("--scratch", default="/tmp/heldtospec-mutate")
    arguments = parser.parse_args(argv[1:])

    root = Path(__file__).resolve().parent.parent
    source = (root / arguments.target).read_text(encoding="utf-8")
    positions = _mutable_positions(source)
    if not positions:
        print("no mutable operators found", file=sys.stderr)
        return 2

    scratch = Path(arguments.scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    trees = [str(t) for t in _make_worktrees(root, scratch, arguments.workers)]
    print(f"{len(positions)} mutants, {arguments.workers} workers", flush=True)

    jobs = [(i, s, e, r) for i, (s, e, r) in enumerate(positions)]
    killed, survivors = 0, []
    manager = multiprocessing.Manager()
    available = manager.Queue()
    for tree in trees:
        available.put(tree)
    with ProcessPoolExecutor(
        max_workers=arguments.workers,
        initializer=_init,
        initargs=(available, arguments.target, arguments.tests, source),
    ) as pool:
        for _index, died, line, was, now in pool.map(_run_one, jobs, chunksize=1):
            if died:
                killed += 1
            else:
                survivors.append((line, was, now))

    total = len(positions)
    print(
        f"MUTANTS {total}  KILLED {killed}  SURVIVED {len(survivors)}  "
        f"SCORE {100 * killed / total:.1f}%"
    )
    for line, was, now in sorted(survivors):
        print(f"  survivor line {line}: {was!r} -> {now!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
