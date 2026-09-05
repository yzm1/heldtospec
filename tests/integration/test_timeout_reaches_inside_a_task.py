"""`--timeout` must apply to a run with one task, and must report exit 8.

The timeout is cooperative: something has to poll it. The evaluator polled once
per *slice*, and `scope: each_column` yields a single slice and iterates the
columns inside the handler - so a config with one task had exactly one
checkpoint, taken before any work, and the timeout never fired however long the
run took. Measured on a 3M-row file, four metrics over eight columns:

    six tasks, --timeout 3  -> exit 8 at 4.99s   (fires between tasks)
    one task,  --timeout 3  -> exit 0 at 4.95s   (never fires)

One task is an ordinary way to write a config, so "Global pipeline timeout in
seconds" was not true for a large share of real usage. Finding 438 fixed the
mechanism; this is about where it is polled.

**Polling more often exposed a second defect**, which is why this file checks the
exit code and not just that the run stopped. Once the timeout fired *inside* a
task, three layers in turn caught it as an ordinary task failure - the slice
handler, `_run_single_task`, and the task loop - and the run reported exit 4 with
"Pipeline completed with metric execution errors". That is finding 439's defect
arriving by a different route: the right thing happening, reported as the wrong
thing. A timeout ends the *run*; it is not a task failing, and it has to reach
the CLI to be mapped to `ExitCode.TIMEOUT_ERROR`.
"""

import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Wide enough that a per-column checkpoint has somewhere to land, and slow
#: enough that the work clearly outlives the budget below.
ROWS = 2_000_000
COLUMNS = 8

#: A budget is derived from measured work rather than hard-coded, so the tests
#: mean the same thing on a fast machine and a slow one. A fixed constant either
#: proves nothing on fast hardware (the run finishes inside it, and exit 0 is
#: correct) or turns flaky on slow hardware.


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    import numpy as np
    import polars as pl

    rng = np.random.default_rng(0)
    path = tmp_path_factory.mktemp("timeout") / "big.parquet"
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


@pytest.fixture(scope="module")
def budget(tmp_path_factory, data):
    """Seconds of work the pipeline needs, over a startup baseline, divided by
    three. Interpreter startup here is comparable to the work itself, which is
    why it is measured and subtracted rather than guessed - the mistake finding
    438 records making twice.
    """
    tmp_path = tmp_path_factory.mktemp("budget")
    trivial = tmp_path / "trivial.yaml"
    trivial.write_text(
        f"sources: [{{name: s, files: [{{alias: a, path: {data}}}]}}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n",
        encoding="utf-8",
    )
    # Measured three times each, taking the minimum of *each* series.
    #
    # A single pair of wall-clock samples is not a measurement when other
    # tests are running: under `-n auto` this saw an 18.41s "baseline" for a
    # one-metric config and a *negative* 2.63s of work, because the trivial
    # run happened to be the one that got descheduled.
    #
    # Keeping the largest *difference* was the first answer and it fails the
    # other way. `max(full - trivial)` is largest when the *full* run is the
    # descheduled one, which overstates the work, which makes the budget too
    # generous -- and a run that finishes inside its budget never times out.
    # Seen once under `-n auto`: "expected TIMEOUT_ERROR, got 0".
    #
    # The minimum of a series is its least-interfered sample, so the honest
    # estimate is min(full) - min(trivial): the cheapest full run against the
    # cheapest baseline. Both ends are then the closest each has come to
    # running alone, and the result cannot be inflated by either.
    attempts = range(3)
    full = min(_run(_config(tmp_path, data, tasks=1))[1] for _ in attempts)
    baseline = min(_run(trivial)[1] for _ in attempts)
    work = full - baseline
    assert work > 0.3, (
        f"only {work:.2f}s of work across three attempts; this dataset is too "
        "small for a timeout test to mean anything, or the machine is too "
        "loaded to measure on"
    )
    return round(work / 3, 3)


def _run(config, *flags):
    started = time.time()
    completed = subprocess.run(
        [sys.executable, "-m", "heldtospec", "-c", str(config), *flags],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    return (
        completed.returncode,
        time.time() - started,
        completed.stdout + completed.stderr,
    )


def test_the_work_really_outlives_the_budget(tmp_path, data, budget):
    """The premise, and the trap finding 438 records falling into twice.

    A run that finishes inside its timeout exits 0 *correctly*, so this has to
    establish that the work alone - not the work plus interpreter startup -
    exceeds the budget. My first version asserted on total wall time and passed
    while the actual work took under a second, which is the same mistake 438
    describes: "2.07s looked like proof until startup measured 2.17s".
    """
    exit_code, _, _ = _run(_config(tmp_path, data, tasks=1))
    assert exit_code == 0, "the untimed run must succeed, or nothing below holds"
    assert budget > 0, budget


def test_a_single_task_run_times_out(tmp_path, data, budget):
    exit_code, _, output = _run(
        _config(tmp_path, data, tasks=1), "--timeout", str(budget)
    )
    assert exit_code == 8, f"expected TIMEOUT_ERROR, got {exit_code}"
    assert "timed out" in output.lower()


def test_a_multi_task_run_still_times_out(tmp_path, data, budget):
    """The path that already worked, pinned so the new checkpoint cannot break
    it."""
    exit_code, _, output = _run(
        _config(tmp_path, data, tasks=4), "--timeout", str(budget)
    )
    assert exit_code == 8
    assert "timed out" in output.lower()


def test_a_generous_timeout_does_not_fire(tmp_path, data, budget):
    """Over-eager polling would be its own defect - a timeout that trips on a
    run well inside its budget is worse than one that never trips."""
    exit_code, _, output = _run(_config(tmp_path, data, tasks=1), "--timeout", "120")
    assert exit_code == 0
    assert "timed out" not in output.lower()


def test_the_timeout_is_not_reported_as_a_metric_error(tmp_path, data, budget):
    """The regression the propagation fix exists for. Exit 4 and "metric
    execution errors" tells a CI job the data is broken when the truth is the
    run ran long."""
    exit_code, _, output = _run(
        _config(tmp_path, data, tasks=1), "--timeout", str(budget)
    )
    assert exit_code != 4
    assert "metric execution errors" not in output
