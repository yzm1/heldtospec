"""Every benchmark must import cleanly the way its README says to run it.

`benchmarks/README.md` documents one invocation throughout:

    python benchmarks/<script>.py

That puts `benchmarks/` on `sys.path[0]` and *not* the repository root, so a
top-level `from benchmarks.x import ...` raises `ModuleNotFoundError: No module
named 'benchmarks'` before the script runs a line. Every benchmark uses the
flat form for that reason -- except `bench_metrics.py`, which mixed the two:
`from memory_utils import MemoryTracker` on one line and
`from benchmarks.generate_test_data import ...` four lines later. It could not
be run at all, and nothing noticed, because no test imports these and CI only
invokes `ci_runner.py`.

A guarded import is fine and is why the rule is about unguarded ones:
`bench_sink_vs_write.py` wraps its package-form import in `try/except
ImportError` with a working fallback, so it runs either way.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

BENCHMARKS = Path(__file__).resolve().parents[2] / "benchmarks"


def _scripts() -> list[Path]:
    return sorted(p for p in BENCHMARKS.glob("*.py") if p.name != "__init__.py")


def test_there_are_benchmarks_to_check():
    """Guard: an empty glob would make the sweep below vacuous."""
    assert len(_scripts()) >= 15


def _unguarded_package_imports(tree: ast.Module) -> list[str]:
    """`benchmarks.*` imports not wrapped in a try that handles ImportError."""
    guarded: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try) and any(
            handler.type is not None
            and "ImportError" in ast.dump(handler.type)
            or handler.type is None
            for handler in node.handlers
        ):
            for statement in ast.walk(node):
                guarded.add(id(statement))

    found = []
    for node in ast.walk(tree):
        if id(node) in guarded:
            continue
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
            "benchmarks"
        ):
            found.append(f"line {node.lineno}: from {node.module} import ...")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("benchmarks"):
                    found.append(f"line {node.lineno}: import {alias.name}")
    return found


@pytest.mark.parametrize("script", _scripts(), ids=lambda p: p.name)
def test_a_benchmark_does_not_import_its_own_package_unguarded(script: Path):
    tree = ast.parse(script.read_text(encoding="utf-8"))

    offenders = _unguarded_package_imports(tree)

    assert not offenders, (
        f"{script.name} imports the `benchmarks` package at import time, but "
        "README.md runs these as `python benchmarks/<script>.py`, which puts "
        "this directory on the path rather than the repository root. Use the "
        "flat form (`from memory_utils import ...`) as its siblings do, or "
        "guard it with try/except ImportError and a fallback:\n  "
        + "\n  ".join(offenders)
    )
