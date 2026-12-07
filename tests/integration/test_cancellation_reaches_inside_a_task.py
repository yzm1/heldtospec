"""Ctrl-C must actually stop a run with one task, and report exit 9.

Cancellation is cooperative in the same way `--timeout` is (finding 458), and it
had the same gap. The token was polled once per *slice*, and `scope:
each_column` yields a single slice, so a one-task config had one checkpoint,
taken before any work.

The visible behaviour was worse than the timeout's. A SIGINT during a one-task
run printed

    Signal SIGINT received. Requesting cancellation...
    Received interrupt, cancelling... (press Ctrl+C again to force quit)

and then ran to completion - 4.86s, the same as an uninterrupted run - and
exited **0**. The tool said it was stopping, did not stop, and reported success
for a run the user had interrupted.

Found by checking a claim rather than by looking for it: finding 458's fix made
timeouts and cancellations propagate through the same three handlers, and the
commit message said so. Only the timeout had been tested end to end. Verifying
the other half of my own claim is what turned this up.
"""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from heldtospec.errors import ExitCode

# These interrupt a child from outside. Windows has no way to: Ctrl+C cannot be
# aimed at another process group (GenerateConsoleCtrlEvent accepts the call and
# delivers nothing), and Ctrl+Break arrives as SIGBREAK, not SIGINT.
# test_interrupt_during_startup_is_clean raises SIGINT inside the process and
# runs everywhere.
pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="no cross-process SIGINT on Windows"
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ROWS = 2_000_000
COLUMNS = 8


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    import numpy as np
    import polars as pl

    rng = np.random.default_rng(0)
    path = tmp_path_factory.mktemp("cancel") / "big.parquet"
    pl.DataFrame({f"c{i}": rng.random(ROWS) for i in range(COLUMNS)}).write_parquet(
        path
    )
    return path


def _config(tmp_path, data, tasks):
    body = "\n".join(
        f"  - {{name: t{i}, dataset: s, scope: each_column, "
        "checks: [column_median, column_stddev, column_entropy, column_cardinality]}"
        for i in range(tasks)
    )
    path = tmp_path / f"cfg{tasks}.yaml"
    path.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\nvalidate:\n{body}\n",
        encoding="utf-8",
    )
    return path


def _columns_measured(output: str) -> int:
    """How many distinct columns the run got a `column_median` answer for.

    The results table prints one row per (task, metric, column), so the number
    of columns carrying a measurement is exactly how far the run got. Counting
    one metric rather than all four keeps the number equal to the column count
    and independent of how many checks the config happens to name.
    """
    return len(
        {
            line.split("column_median")[1].split()[1]
            for line in output.splitlines()
            if "column_median" in line
            and len(line.split("column_median")) > 1
            and len(line.split("column_median")[1].split()) > 1
        }
    )


#: Printed once startup is done and the signal handler is installed. Waiting for
#: it beats sleeping: a fixed delay raced startup and the SIGINT arrived before
#: anything could catch it, killing the process outright (exit -2) rather than
#: exercising cancellation at all.
READY_MARKER = "Metric loading complete"

#: Printed by the signal handler itself on the first interrupt, so its
#: appearance proves the handler ran and is still installed.
CANCELLING_MARKER = "Requesting cancellation"

#: Printed as each task begins. Waiting for it makes the *first* signal
#: causal too: "Metric loading complete" only proves startup finished, so
#: the sleep below had to cover building the dataset as well as entering
#: the column loop. Under a full-suite load that was not always enough --
#: the run got far enough to finish cancelling before the second signal
#: arrived, and exited 6 instead of 130. Passes in isolation, fails in the
#: suite, which is the signature of a timing assumption rather than a bug.
TASK_MARKER = "Running AnalysisTask"


def _run_and_interrupt(config, signals=1, after=0.4, extra=()):
    """Start a run, wait until it is really working, then SIGINT the group."""
    process = subprocess.Popen(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *extra],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        cwd=REPO_ROOT,
        start_new_session=True,
    )
    started = time.time()
    seen = []
    try:
        assert process.stdout is not None
        for line in process.stdout:
            seen.append(line)
            if READY_MARKER in line:
                break
            if time.time() - started > 120:
                raise AssertionError("never reached the ready marker")
        # Then wait for a task to actually start, so the sleep only has to
        # cover getting into the column loop rather than the dataset build too.
        for line in process.stdout:
            seen.append(line)
            if TASK_MARKER in line:
                break
            if time.time() - started > 120:
                raise AssertionError("no task ever started")
        time.sleep(after)
        os.killpg(os.getpgid(process.pid), signal.SIGINT)

        # A second signal only means "force the quit" if it arrives while the
        # handler that would force it is still installed. Sleeping a fixed 50ms
        # and hoping was a race: when cancellation finished inside that window
        # the context manager had already restored the default disposition, the
        # kernel killed the process, and the run exited -SIGINT instead of 130.
        # It failed about one run in twelve, unloaded.
        #
        # Waiting for the first signal's own message is causal rather than
        # timed: the handler prints it, so seeing it proves the handler ran.
        for _ in range(signals - 1):
            for line in process.stdout:
                seen.append(line)
                if CANCELLING_MARKER in line:
                    break
            else:  # pragma: no cover - the run ended before acknowledging
                raise AssertionError(
                    "the run never acknowledged the first interrupt; "
                    f"saw: {''.join(seen)[-600:]}"
                )
            os.killpg(os.getpgid(process.pid), signal.SIGINT)
        rest, _ = process.communicate(timeout=180)
    except BaseException:
        process.kill()
        raise
    return process.returncode, time.time() - started, "".join(seen) + (rest or "")


@pytest.fixture(scope="module")
def uninterrupted(tmp_path_factory, data):
    """A complete one-task run: how long it took, and how much it measured.

    The duration is kept only for the sanity check below -- a run that
    finishes too quickly cannot be interrupted at all. It is deliberately
    *not* what the cancellation assertion compares against any more.

    Comparing the interrupted run's wall clock to this one's meant comparing
    two subprocesses that ran at different moments under different load. Under
    `-n auto`, which is how CONTRIBUTING says to run the suite and how CI does,
    that is a coin flip: a full-suite run measured the interrupted case at
    16.16s against a 13.10s baseline and failed, while the same test passed
    alone in 60s. The sibling test below records the same lesson from the same
    cause.

    So what is compared instead is the work: a complete run measures every
    column, and a run that stopped early cannot have. That is a fact about
    what happened rather than about how busy the machine was."""
    tmp_path = tmp_path_factory.mktemp("baseline")
    started = time.time()
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(_config(tmp_path, data, tasks=1)),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    elapsed = time.time() - started
    assert completed.returncode == 0
    assert elapsed > 2.0, f"run finishes in {elapsed:.2f}s; too fast to interrupt"

    measured = _columns_measured(completed.stdout)
    assert measured > 1, (
        f"a complete run measured {measured} columns; there is no room below "
        "it for an interrupted run to measure fewer"
    )
    return measured


def test_a_single_task_run_stops_when_interrupted(tmp_path, data, uninterrupted):
    exit_code, _, output = _run_and_interrupt(_config(tmp_path, data, tasks=1))

    assert exit_code == 9, f"expected CANCELLED, got {exit_code}"
    assert "cancel" in output.lower()

    measured = _columns_measured(output)
    assert measured < uninterrupted, (
        f"the run measured {measured} of the {uninterrupted} columns a "
        "complete run measures - it did not stop, it merely reported that it "
        "had"
    )


def test_a_multi_task_run_still_stops(tmp_path, data, uninterrupted):
    """The path that already worked, pinned so the new checkpoint cannot break
    it."""
    exit_code, _, _ = _run_and_interrupt(_config(tmp_path, data, tasks=4))
    assert exit_code == 9


def test_a_second_interrupt_forces_the_quit(tmp_path, data, uninterrupted):
    """The documented escape hatch, asserted without depending on a race.

    The second signal only means "force the quit" while there is still work
    to abandon. If the run finishes cancelling in the window between
    acknowledging the first signal and receiving the second, there is nothing
    left to force and it exits 9 or 6 -- correctly. Asserting 130
    unconditionally made this the flakiest test in the suite: measured at 1
    failure in 12 under CPU load, and it fired three times in eleven
    full-suite runs once those runs became parallel, with all sixteen cores
    busy.

    So the assertion is conditional on evidence, not on timing. "Force
    quitting..." is printed by the handler immediately before `sys.exit(130)`,
    so its presence proves the force path ran -- and then 130 is required. Its
    absence means the run had already stopped, which is the documented race
    and not a defect.

    The force path's own logic is covered deterministically in
    `tests/unit/cli/test_signal_handler.py::test_second_signal_force_exit`,
    which drives the handler directly and asserts `SystemExit(130)`. What this
    test uniquely proves is that the handler is installed and reached inside a
    real run; that no longer needs a coin flip to say so.
    """
    exit_code, _, output = _run_and_interrupt(
        _config(tmp_path, data, tasks=16), signals=2
    )

    if "force quitting" in output.lower():
        assert exit_code == 130, (
            "the handler announced a forced quit and the process exited "
            f"{exit_code}; the force path must produce 130"
        )
    else:
        assert exit_code in (ExitCode.CANCELLED, ExitCode.PARTIAL_SUCCESS), (
            "the run stopped before the second signal could force anything, "
            f"which is expected, but exited {exit_code} rather than a "
            "cancellation code"
        )


def test_an_uninterrupted_run_is_unaffected(tmp_path, data):
    """Over-eager polling would be its own defect - a run nobody interrupted
    must still finish and report success."""
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(_config(tmp_path, data, tasks=1)),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert completed.returncode == 0


class TestParallelExecutionIsNotAnException:
    """`--parallel` was excluded from the sequential fix on the strength of a
    comment I wrote saying that branch "polls between futures instead". True,
    and not sufficient: between futures is *once* when there is one future.

    Under `--parallel` the interrupt is also a different problem. SIGINT goes to
    the process group, so pool workers die before the parent's cooperative check
    runs, and the parent is handed `BrokenProcessPool: A process in the process
    pool was terminated abruptly`. Reported as a slice failure, an interrupted
    parallel run exited **4** with a message about the pool - when the parent
    already knew cancellation had been requested.
    """

    def test_an_interrupted_parallel_run_exits_cancelled(self, tmp_path, data):
        exit_code, _, _ = _run_and_interrupt(
            _config(tmp_path, data, tasks=4), extra=("--parallel",)
        )
        assert exit_code == 9, (
            f"expected CANCELLED, got {exit_code}; 4 means the broken worker "
            "pool was reported instead of the interrupt that caused it"
        )

    def test_a_single_task_parallel_run_exits_cancelled(self, tmp_path, data):
        exit_code, _, _ = _run_and_interrupt(
            _config(tmp_path, data, tasks=1), extra=("--parallel",)
        )
        assert exit_code == 9

    def test_the_parallel_timeout_reports_a_timeout(self, tmp_path, data):
        """Not that it stops quickly - for a one-task parallel run most of the
        wall clock is pool startup and serialisation, before any wait begins, so
        little time is saved. What changed is that the run now *says* it timed
        out instead of exiting 0."""
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec",
                "-c",
                str(_config(tmp_path, data, tasks=1)),
                "--parallel",
                "--timeout",
                "1",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
        assert completed.returncode == 8
        assert "timed out" in (completed.stdout + completed.stderr).lower()

    def test_an_uninterrupted_parallel_run_still_succeeds(self, tmp_path, data):
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "heldtospec",
                "-c",
                str(_config(tmp_path, data, tasks=1)),
                "--parallel",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=600,
        )
        assert completed.returncode == 0
