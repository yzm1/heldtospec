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
import hashlib
import io
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tokenize
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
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


#: Token types whose contents are text, not code. `FSTRING_MIDDLE` matters on
#: 3.12 and later, where an f-string is no longer one STRING token: without it
#: `"non-numeric"` inside a log message is mutated to `"non+numeric"`, a mutant
#: no test can kill.
_MASKED_TOKENS = {tokenize.STRING, tokenize.COMMENT} | {
    getattr(tokenize, name)
    for name in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END")
    if hasattr(tokenize, name)
}


def _offset(source: str, line: int, column: int) -> int:
    """Character offset of a (1-based line, 0-based column) token position."""
    lines = source.splitlines(keepends=True)
    return sum(len(text) for text in lines[: line - 1]) + column


def _mutable_positions(source: str) -> list[tuple[int, int, str]]:
    """Every mutable operator outside comments and string literals.

    Masked with `tokenize` rather than regex. A regex over triple-quoted
    strings misses ordinary and f-strings, so `"non-numeric"` in a log message
    became `"non+numeric"` -- a mutant no test can kill because it changes only
    text. Eight of them were reported as survivors before this, which is the
    kind of noise that sends someone writing tests for nothing.

    Blanked rather than removed so offsets still index into the original.
    """
    masked = list(source)
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type not in _MASKED_TOKENS:
                continue
            if not hasattr(token, "start"):  # pragma: no cover - defensive
                continue
            start = _offset(source, *token.start)
            end = _offset(source, *token.end)
            for index in range(start, min(end, len(masked))):
                if masked[index] != "\n":
                    masked[index] = " "
    except (tokenize.TokenError, IndentationError):  # pragma: no cover
        pass
    masked = "".join(masked)
    found = []
    for pattern, replacement in SWAPS:
        for match in re.finditer(pattern, masked):
            if _is_parameter_marker(masked, match.start(), match.end()):
                continue
            found.append((match.start(), match.end(), replacement))
    return sorted(found)


def _is_parameter_marker(masked: str, start: int, end: int) -> bool:
    """A bare `*` or `/` in a parameter list is a marker, not an operator.

    `def f(a, *, b)` and `def f(a, /, b)` are both legal, so swapping one for
    the other produces a mutant that changes the calling convention and nothing
    a test can see -- noise of the same kind as mutating text inside a string.
    A marker is the only `*` or `/` whose neighbours are both list punctuation.
    """
    if masked[start:end] not in ("*", "/"):
        return False
    before = masked[:start].rstrip()
    after = masked[end:].lstrip()
    return bool(before) and before[-1] in "(," and bool(after) and after[0] in ",)"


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


def _init(trees, target: str, tests: list[str], source: str, timeout: float) -> None:
    # Each worker claims one tree from the queue, so two mutants never write
    # the same file. Reading a slot from the environment does not work here:
    # every worker inherits the same environment and would claim tree zero.
    _STATE["tree"] = Path(trees.get())
    _STATE["target"] = target
    _STATE["tests"] = tests
    _STATE["source"] = source
    _STATE["timeout"] = timeout


def _run_one(job: tuple[int, int, int, str]) -> tuple[int, bool, int, str, str, bool]:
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
            timeout=float(_STATE["timeout"]),
        )
        died = completed.returncode != 0
        timed_out = False
    except subprocess.TimeoutExpired:
        # A hang is a detected change *when the suite would otherwise finish*.
        # When the reach itself runs close to the limit, every mutant expires
        # and every one is scored killed, so the run reports a perfect score it
        # never measured. Counted separately for that reason: a timeout is
        # "could not look", and only the total below decides whether the run
        # means anything.
        died = True
        timed_out = True
    finally:
        target.write_text(original, encoding="utf-8")
    line = source[:start].count("\n") + 1
    return index, died, line, source[start:end].strip(), replacement, timed_out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="Module to mutate, relative to the repo root")
    parser.add_argument("tests", nargs="+", help="Test paths the mutants must survive")
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))
    parser.add_argument(
        "--scratch",
        default=None,
        help=(
            "Where to build the worker trees. Defaults to a directory unique "
            "to this run, which is removed afterwards. Pass a path to keep "
            "the trees for inspection -- but not while another run is using "
            "it: see below."
        ),
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help=(
            "Seconds a single mutant may take. Defaults to four times the "
            "unmutated reach, with a floor of 300. An expiring mutant is "
            "counted as killed without evidence, so a limit set below the "
            "reach makes every score a perfect one."
        ),
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help=(
            "Append this run's score to the mutation baseline, with the "
            "hashes of the module and every test path it was measured "
            "against. `tools/check_mutation_baseline.py` reports an entry as "
            "stale once any of those files changes."
        ),
    )
    arguments = parser.parse_args(argv[1:])

    root = Path(__file__).resolve().parent.parent
    source = (root / arguments.target).read_text(encoding="utf-8")
    positions = _mutable_positions(source)
    if not positions:
        print("no mutable operators found", file=sys.stderr)
        return 2

    # Unique per run, because `_make_worktrees` starts by deleting whatever is
    # already at `w0..wN`. Two runs sharing one scratch directory therefore
    # delete each other's trees mid-flight, and the second one's copy lands on
    # top of the first one's workers while they are reading. The visible
    # symptom is the refusal below firing on paths that are plainly in HEAD.
    # The invisible one is worse and is the same hazard that refusal exists
    # for: a worker reading a tree that is missing files fails to collect, the
    # nonzero exit is indistinguishable from a killed mutant, and the run
    # reports a score it did not measure. Measuring several modules at once is
    # the obvious thing to do, so it must not be the dangerous thing to do.
    if arguments.scratch is not None:
        scratch = Path(arguments.scratch)
        remove_when_done = False
    else:
        scratch = Path(tempfile.mkdtemp(prefix="heldtospec-mutate-"))
        remove_when_done = True

    try:
        return _measure(
            root, source, positions, trees_root=scratch, arguments=arguments
        )
    finally:
        if remove_when_done:
            shutil.rmtree(scratch, ignore_errors=True)


def _measure(
    root: Path,
    source: str,
    positions: list,
    *,
    trees_root: Path,
    arguments: argparse.Namespace,
) -> int:
    scratch = trees_root
    scratch.mkdir(parents=True, exist_ok=True)
    trees = [str(t) for t in _make_worktrees(root, scratch, arguments.workers)]

    # The copies come from HEAD, so a test path that exists only on disk is
    # absent from every one of them. pytest then fails to collect, a collection
    # error exits nonzero, and nonzero is indistinguishable from a killed
    # mutant: the run reports a perfect score and means nothing. Observed twice
    # while building this. Refuse instead of measuring nothing.
    missing = [t for t in arguments.tests if not (Path(trees[0]) / t).exists()]
    if missing:
        print(
            "these test paths are not in HEAD, so the worker copies lack them "
            f"and every mutant would look killed: {missing}\n"
            "commit them first, or point at committed paths.",
            file=sys.stderr,
        )
        return 2

    # How long the reach takes unmutated, which sets the per-mutant limit.
    #
    # A fixed 300s limit silently voids any measurement whose reach runs near
    # it: every mutant expires, every expiry is scored as a kill, and the run
    # reports a perfect score it never took. That happened here --
    # `history/store.py` returned 6 of 6 against a reach that takes 379
    # seconds, which is not a measurement of anything.
    baseline_started = time.perf_counter()
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *arguments.tests,
            "-q",
            "-p",
            "no:randomly",
            "--no-header",
            "-p",
            "no:cacheprovider",
        ],
        cwd=trees[0],
        capture_output=True,
        text=True,
    )
    baseline_seconds = time.perf_counter() - baseline_started
    timeout = (
        arguments.timeout
        if arguments.timeout is not None
        else max(300.0, baseline_seconds * 4)
    )
    print(
        f"reach runs in {baseline_seconds:.0f}s unmutated; "
        f"per-mutant limit {timeout:.0f}s",
        flush=True,
    )

    print(f"{len(positions)} mutants, {arguments.workers} workers", flush=True)

    jobs = [(i, s, e, r) for i, (s, e, r) in enumerate(positions)]
    killed, survivors, timed_out = 0, [], 0
    manager = multiprocessing.Manager()
    available = manager.Queue()
    for tree in trees:
        available.put(tree)
    with ProcessPoolExecutor(
        max_workers=arguments.workers,
        initializer=_init,
        initargs=(available, arguments.target, arguments.tests, source, timeout),
    ) as pool:
        for _index, died, line, was, now, expired in pool.map(
            _run_one, jobs, chunksize=1
        ):
            if expired:
                timed_out += 1
            if died:
                killed += 1
            else:
                survivors.append((line, was, now))

    total = len(positions)
    print(
        f"MUTANTS {total}  KILLED {killed}  SURVIVED {len(survivors)}  "
        f"SCORE {100 * killed / total:.1f}%"
    )
    if timed_out:
        # Reported separately and loudly. A mutant that expired was not shown
        # to be detected; it was not observed at all, and counting it as a kill
        # is the difference between "found nothing" and "could not look".
        print(
            f"WARNING {timed_out} of {total} mutants hit the {timeout:.0f}s "
            f"limit and are counted as killed without evidence. "
            f"The score above is an upper bound, not a measurement.",
            file=sys.stderr,
        )
    for line, was, now in sorted(survivors):
        print(f"  survivor line {line}: {was!r} -> {now!r}")

    if arguments.record:
        if timed_out:
            print(
                f"refusing to record {arguments.target}: {timed_out} mutant(s) "
                f"expired, so the score is not a measurement. Narrow the reach "
                f"or raise the limit.",
                file=sys.stderr,
            )
            return 2
        _record(root, arguments, killed, total, survivors)
    return 0


BASELINE = "mutation-baseline.json"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _record(
    root: Path,
    arguments: argparse.Namespace,
    killed: int,
    total: int,
    survivors: list,
) -> None:
    """Write this run into the baseline, with what it was measured against.

    The score alone is not reproducible: it is a function of the module *and*
    the test paths the mutants were run against, and this driver takes that
    list on the command line. A baseline recording only the number would let a
    later reader re-run with a different reach and get a different answer with
    no indication that anything had changed. So the reach is stored, and every
    file in it is hashed.
    """
    baseline_path = root / BASELINE
    entries = {}
    if baseline_path.exists():
        entries = {
            entry["module"]: entry
            for entry in json.loads(baseline_path.read_text(encoding="utf-8"))
        }

    entries[arguments.target] = {
        "module": arguments.target,
        "killed": killed,
        "mutants": total,
        # The driver is part of the measurement. A score taken by a version of
        # this file that counted expired mutants as killed is stale in a way
        # hashing the module and its reach cannot see -- the inputs are
        # unchanged and the number is wrong. Recording it means a fix to the
        # instrument invalidates every entry taken before it, which is the
        # honest consequence.
        "driver": _digest(Path(__file__).resolve()),
        "survivors": [
            {"line": line, "from": was, "to": now}
            for line, was, now in sorted(survivors)
        ],
        "reach": sorted(arguments.tests),
        "hashes": {
            path: _digest(root / path)
            for path in [arguments.target, *sorted(arguments.tests)]
        },
        "measured_at": datetime.now(timezone.utc).date().isoformat(),
    }

    baseline_path.write_text(
        json.dumps([entries[key] for key in sorted(entries)], indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    print(f"recorded {arguments.target} in {BASELINE}")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
