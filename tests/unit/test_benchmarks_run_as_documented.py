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

A guarded import is allowed by the rule below, but a guard can hide a broken
import: `bench_sink_vs_write.py` once wrapped `from benchmarks.memory_utils
import monitor_memory` -- a name that never existed -- in `try/except
ImportError`, so it always fell back to tracemalloc, which cannot see Polars'
native allocations, and printed "Peak Memory: 0.00 MB". The last test pins
that every name a benchmark imports from `memory_utils` exists there.
"""

from __future__ import annotations

import ast
import importlib.util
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


def _memory_utils_names() -> set[str]:
    spec = importlib.util.spec_from_file_location(
        "benchmark_memory_utils", BENCHMARKS / "memory_utils.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(vars(module))


@pytest.mark.parametrize("script", _scripts(), ids=lambda p: p.name)
def test_every_memory_utils_import_exists(script: Path):
    tree = ast.parse(script.read_text(encoding="utf-8"))
    available = _memory_utils_names()

    missing = [
        f"line {node.lineno}: {alias.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        and (node.module or "").split(".")[-1] == "memory_utils"
        for alias in node.names
        if alias.name not in available
    ]

    assert not missing, (
        f"{script.name} imports names that memory_utils.py does not define:\n  "
        + "\n  ".join(missing)
    )


def test_sink_benchmark_measures_rss_rather_than_tracemalloc():
    """Polars allocates natively; only process RSS sees its write buffers."""
    source = (BENCHMARKS / "bench_sink_vs_write.py").read_text(encoding="utf-8")
    tree = ast.parse(source)

    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "memory_utils"
        for alias in node.names
    }
    assert "MemoryTracker" in imported
    assert "tracemalloc" not in source
