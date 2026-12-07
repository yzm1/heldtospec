"""Ctrl-C while the CLI is still importing must not print a traceback.

Importing `heldtospec.cli.main` takes over two seconds, and no signal handler
exists until it finishes. An interrupt in that window hit Python's default
disposition and printed a KeyboardInterrupt traceback of roughly seventeen
frames, most of them inside `importlib._bootstrap_external`. To a user that
reads as HeldToSpec crashing rather than as their own keystroke -- and it is the
likeliest moment to interrupt, because nothing has been printed yet so the run
looks stalled.

Cancelling a *run* was already correct and stays so: it exits
`ExitCode.CANCELLED` with the pipeline stopped. This covers only the window
before a run exists.

The guard cannot cover every moment, and the last test here pins the part it
misses rather than leaving it implied: the console script imports the `heldtospec`
package before `heldtospec.__main__` exists to guard anything, so roughly the
first 0.7s of startup is still bare. Closing that needs `heldtospec/__init__.py`
to stop importing its world eagerly, which is a separate change.
"""

from __future__ import annotations

import builtins
import signal
import subprocess
import sys

import pytest

import heldtospec.__main__ as entry
from heldtospec.__main__ import INTERRUPTED_EXIT_CODE


def test_the_conventional_code_is_used():
    """128 + SIGINT. Deliberately not ExitCode.CANCELLED, which claims a run
    was stopped part way; during startup there is no run to stop."""
    assert 128 + int(signal.SIGINT) == INTERRUPTED_EXIT_CODE


def _run_with_interrupt_raised_by(monkeypatch, where: str, capsys):
    """Drive `main()` with a KeyboardInterrupt from the import or from the run."""
    if where == "import":
        real_import = builtins.__import__

        def interrupting_import(name, *args, **kwargs):
            if name.endswith("cli.main") or name == "heldtospec.cli.main":
                raise KeyboardInterrupt
            return real_import(name, *args, **kwargs)

        monkeypatch.delitem(sys.modules, "heldtospec.cli.main", raising=False)
        monkeypatch.setattr(builtins, "__import__", interrupting_import)
    else:
        # `sys.modules`, not `import heldtospec.cli.main`: `heldtospec/cli/__init__.py`
        # does `from .main import main`, which binds the *function* to the name
        # `heldtospec.cli.main`, shadowing the submodule of the same name.
        import heldtospec.cli.main  # noqa: F401  (ensure it is in sys.modules)

        def interrupting_run():
            raise KeyboardInterrupt

        monkeypatch.setattr(
            sys.modules["heldtospec.cli.main"], "main", interrupting_run
        )

    with pytest.raises(SystemExit) as exited:
        entry.main()
    return exited.value.code, capsys.readouterr().err


@pytest.mark.parametrize("where", ["import", "run"])
def test_an_interrupt_exits_cleanly_wherever_it_lands(monkeypatch, capsys, where):
    code, stderr = _run_with_interrupt_raised_by(monkeypatch, where, capsys)

    assert code == INTERRUPTED_EXIT_CODE
    assert "Interrupted" in stderr
    assert "Traceback" not in stderr


def test_a_normal_exit_passes_straight_through(monkeypatch, capsys):
    """`sys.exit` raises SystemExit, which is not an Exception and must not be
    mistaken for an interrupt -- otherwise every run would report 130."""
    import heldtospec.cli.main  # noqa: F401

    monkeypatch.setattr(sys.modules["heldtospec.cli.main"], "main", lambda: sys.exit(3))

    with pytest.raises(SystemExit) as exited:
        entry.main()

    assert exited.value.code == 3
    assert "Interrupted" not in capsys.readouterr().err


def test_the_entry_point_still_resolves_to_something_callable():
    """A typo in `[project.scripts]` would otherwise surface only at install."""
    from importlib.metadata import entry_points

    scripts = {e.name: e for e in entry_points(group="console_scripts")}
    assert "heldtospec" in scripts, sorted(scripts)
    assert scripts["heldtospec"].load() is entry.main


@pytest.fixture
def config(tmp_path):
    data = tmp_path / "d.csv"
    data.write_text("a\n1\n2\n")
    path = tmp_path / "c.yaml"
    path.write_text(
        f"sources: [{{name: s, files: [{{alias: m, path: {data}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n"
    )
    return path


def test_a_real_process_interrupted_mid_import_prints_no_traceback(config):
    """The end the mocks cannot reach: a real interpreter, a real SIGINT.

    The interrupt is not raced against a sleep. An earlier version slept 1.1s
    and hoped to land between the two imports; under `-n auto` it sometimes
    landed in the first one instead and failed, because a fixed delay against
    a variable-speed import is not a measurement.

    Instead the helper imports `heldtospec` itself first -- the part this guard
    cannot cover -- and only then arms a timer and calls `main()`, so the
    signal is guaranteed to arrive while `heldtospec.cli.main` is importing,
    however slow or fast the machine is.

    `raise_signal` rather than `os.kill`: on Windows `os.kill` with SIGINT
    terminates the process outright, so nothing is interrupted at all.
    """
    helper = """
import signal, sys, threading
import heldtospec                       # the unguarded window, paid up front
import heldtospec.__main__ as entry
threading.Timer(0.05, lambda: signal.raise_signal(signal.SIGINT)).start()
sys.argv = ["heldtospec", "-c", %r]
entry.main()
"""
    completed = subprocess.run(
        [sys.executable, "-c", helper % str(config)],
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert "Traceback" not in completed.stderr, completed.stderr
    assert "_bootstrap" not in completed.stderr, completed.stderr
    assert "Interrupted" in completed.stderr, completed.stderr
    assert completed.returncode == INTERRUPTED_EXIT_CODE, (
        f"returncode {completed.returncode} "
        "(negative means killed by the signal, so the guard did not run)"
    )


def test_the_window_this_guard_does_not_cover_is_known():
    """Documents the residual gap rather than leaving it to be rediscovered.

    The console script imports the `heldtospec` package before `heldtospec.__main__`
    exists to guard anything, so an interrupt arriving in that window is still
    bare. This asserts the shape of the gap -- that `heldtospec` is imported as a
    side effect of reaching the entry point -- rather than racing a signal
    against it.

    Closing it needs `heldtospec/__init__.py` to stop importing its world eagerly,
    which is a separate change.
    """
    from importlib.metadata import entry_points

    script = {e.name: e for e in entry_points(group="console_scripts")}["heldtospec"]
    assert script.module.startswith("heldtospec."), script.module
