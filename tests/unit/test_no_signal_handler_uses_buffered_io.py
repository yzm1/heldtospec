"""No signal handler may write through a buffered stream or log.

A Python signal handler runs in the main thread between bytecodes, so it can
interrupt that thread mid-write. Reentering the buffer raises:

    RuntimeError: reentrant call inside <_io.BufferedWriter name='<stderr>'>

That is not hypothetical here. `cli/signals.py` printed to `sys.stderr` from
its handler, and a second Ctrl-C landing while the run was inside `logging`'s
`emit()` raised exactly that -- replacing the `sys.exit(130)` on the next
line, so the documented forced-quit hatch silently did nothing and the
process exited 9. About one run in fifteen under load.

`resources.py` had the same shape and was arguably worse: it logged *before*
calling `cleanup_all()`, so a signal arriving during any log write skipped
the cleanup the handler exists to perform.

Both are fixed, and this sweeps for the pattern rather than the two known
cases, because the next handler will be written by someone who has not read
either fix.
"""

import ast
import pathlib

import pytest

SRC = pathlib.Path(__file__).resolve().parents[2] / "src" / "heldtospec"

#: Calls that take a lock or write through a buffer. `print` without a file
#: argument goes to stdout, which has the same problem.
UNSAFE = ("print", "logger", "logging", "warnings")


def _handler_functions() -> list[tuple[str, ast.FunctionDef]]:
    """Every function installed as a signal handler, found structurally.

    Located by `signal.signal(..., handler)` rather than by name, so a
    handler called something else is still checked.
    """
    found: list[tuple[str, ast.FunctionDef]] = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        installed: set[str] = set()
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "signal"
                and len(node.args) >= 2
            ):
                target = node.args[1]
                if isinstance(target, ast.Name):
                    installed.add(target.id)
                elif isinstance(target, ast.Attribute):
                    installed.add(target.attr)
        if not installed:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in installed:
                found.append((f"{path.relative_to(SRC)}::{node.name}", node))
    return found


def test_there_are_handlers_to_check():
    """Guard: finding none would make the sweep below vacuous."""
    assert len(_handler_functions()) >= 2, (
        "no signal handlers found; the structural search has stopped working"
    )


# Parametrised by name alone. Passing the `ast.FunctionDef` objects made the
# test ids contain their memory addresses, which differ per process -- xdist
# then refused to run at all: "Different tests were collected between gw1 and
# gw14". Ids have to be stable across workers, so the node is looked up here
# rather than carried in.
@pytest.mark.parametrize("name", sorted(n for n, _ in _handler_functions()))
def test_a_signal_handler_does_no_buffered_io(name):
    func = dict(_handler_functions())[name]
    offenders = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        root = None
        if isinstance(target, ast.Name):
            root = target.id
        elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
            root = target.value.id
        if root in UNSAFE:
            offenders.append(f"{root} at line {node.lineno}")

    assert not offenders, (
        f"{name} performs buffered I/O from a signal handler: {offenders}. "
        "It can interrupt the main thread mid-write and raise 'reentrant "
        "call inside <_io.BufferedWriter>', which discards whatever the "
        "handler was about to do. Use `heldtospec.signal_safety.write_signal_safe`."
    )
