"""No test module may register a metric at import time.

The metric registry is process-global and pytest shares a process across a
whole worker, so a `@register` at module scope takes effect during
*collection* -- before any test runs, and for every test that follows.

That is not a hypothetical. `test_no_metric_returns_a_silent_nan.py` snapshots
the registry at import (`RUNNABLE = _runnable_metrics()`) and asserts that
every metric in it runs on an ordinary frame. The snapshot is what protects it
from metrics that tests register later, while they are running. A module-level
registration lands *before* the snapshot, inside it -- so a metric whose whole
purpose is to raise was swept, and an unrelated property test failed in
whichever worker happened to collect both files.

Registering inside a test or fixture is fine and is what these tests should
do: it happens after the snapshot, and cleaning up afterwards keeps the
registry as it was found.

This guard is structural because the failure it prevents is not local. The
file that breaks is not the file that caused it, and which worker sees it
depends on how `--dist loadfile` allocates -- so it can pass for a long time
and then fail on an unrelated change.
"""

from __future__ import annotations

import ast
import pathlib

import pytest

TESTS = pathlib.Path(__file__).resolve().parents[1]

#: Decorators that put something into a process-global registry.
REGISTERING = ("register", "register_scope", "register_output", "register_loader")


def _module_level_registrations(path: pathlib.Path) -> list[str]:
    """Names decorated with a registering decorator at module scope."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []

    offenders = []
    for node in tree.body:  # module scope only, deliberately not ast.walk
        if not isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            continue
        for decorator in node.decorator_list:
            rendered = ast.unparse(decorator)
            root = rendered.split("(")[0].split(".")[-1]
            if root in REGISTERING:
                offenders.append(f"{node.name} (@{root})")
    return offenders


def _test_modules() -> list[pathlib.Path]:
    return sorted(TESTS.rglob("test_*.py")) + sorted(TESTS.rglob("conftest.py"))


def test_there_are_test_modules_to_check():
    """Without this the sweep below can pass having examined nothing."""
    assert len(_test_modules()) >= 100, len(_test_modules())


def test_no_test_module_registers_at_import_time():
    offenders = {
        str(path.relative_to(TESTS)): found
        for path in _test_modules()
        if (found := _module_level_registrations(path))
    }
    assert offenders == {}, (
        "these register into a process-global registry during collection, "
        "which every other test in the worker then sees. Move the "
        "registration inside the test or a fixture, and undo it afterwards "
        f"(`_REGISTRY.pop(name, None)` or `request.addfinalizer`): {offenders}"
    )


def test_the_check_actually_recognises_one(tmp_path):
    """A guard that cannot fire is worse than none, so this shows it fires."""
    offending = tmp_path / "test_probe.py"
    offending.write_text(
        "from heldtospec import register\n\n\n@register\ndef leaky(lf):\n    return 1\n"
    )
    assert _module_level_registrations(offending) == ["leaky (@register)"]


@pytest.mark.parametrize(
    "body",
    [
        "def inside():\n    @register\n    def ok(lf):\n        return 1\n",
        "import pytest\n\n\n@pytest.fixture\ndef ok():\n    return 1\n",
        "class T:\n    def test_x(self):\n        pass\n",
    ],
    ids=["registered inside a function", "a pytest fixture", "a plain class"],
)
def test_the_check_does_not_fire_on_what_is_fine(tmp_path, body):
    path = tmp_path / "test_ok.py"
    path.write_text("from heldtospec import register\n\n\n" + body)
    assert _module_level_registrations(path) == []
