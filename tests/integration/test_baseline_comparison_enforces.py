"""Baseline comparison: what reports, what enforces, and what counts as history.

Three properties, each of which has been wrong here before or is easy to get
wrong again.

**Reporting is not enforcing.** `--compare-to-baseline` once claimed to "Enforce
checks against historical baseline" and did not: it computed a deviation, logged
it at INFO, and never touched the exit code. Reporting is what it does;
`--baseline-tolerance` is what enforces.

**A run is not evidence about itself.** The comparison used to happen *after* the
save, so `get_baseline_metric` returned the current run as part of its own
baseline and the reported deviation was diluted by exactly one sample. At a
one-run window it compared the value against itself and reported no change at
all. That window is the discriminating case and is tested directly: a metric
250x its baseline must report roughly that, not 0%.

**The baseline rolls.** Storing a drifted run moves the baseline toward it, so a
*second* identical drifted run is no longer anomalous. That is correct for a
"last N runs" baseline and is pinned here because it looks like a bug when met by
accident - it cost me a wrong reading while writing this file, until I noticed my
first command had stored the very run the second was being compared against.
"""

import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def workspace(tmp_path):
    import polars as pl

    pl.DataFrame({"v": [1.0] * 100}).write_parquet(tmp_path / "stable.parquet")
    pl.DataFrame({"v": [1.0] * 100 + [500.0] * 100}).write_parquet(
        tmp_path / "drifted.parquet"
    )
    for name in ("stable", "drifted"):
        (tmp_path / f"{name}.yaml").write_text(
            f"sources: [{{name: s, files: [{{alias: a, path: {tmp_path / f'{name}.parquet'}}}]}}]\n"
            "validate:\n"
            "  - {name: t, dataset: s, scope: each_column, checks: [column_mean]}\n",
            encoding="utf-8",
        )
    return tmp_path


def _run(workspace, config, *flags):
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "heldtospec",
            "-c",
            str(workspace / f"{config}.yaml"),
            *flags,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
    )
    return completed.returncode, completed.stdout + completed.stderr


def _seed(workspace, db, runs):
    for _ in range(runs):
        exit_code, output = _run(
            workspace, "stable", "--store-results", "--db-path", str(db)
        )
        assert exit_code == 0, output[-600:]
    with closing(sqlite3.connect(db)) as connection:
        stored = connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    assert stored == runs, f"expected {runs} baseline runs, found {stored}"


def test_comparison_alone_reports_without_failing(workspace):
    db = workspace / "report.db"
    _seed(workspace, db, 5)

    exit_code, output = _run(
        workspace, "drifted", "--db-path", str(db), "--compare-to-baseline"
    )
    assert exit_code == 0, "--compare-to-baseline is documented as reporting only"
    assert "baseline" in output.lower()


def test_a_tolerance_makes_the_deviation_fail_the_run(workspace):
    db = workspace / "enforce.db"
    _seed(workspace, db, 5)

    exit_code, _ = _run(
        workspace,
        "drifted",
        "--db-path",
        str(db),
        "--compare-to-baseline",
        "--baseline-tolerance",
        "5",
    )
    assert exit_code == 3


def test_a_deviation_inside_the_tolerance_passes(workspace):
    """Over-strictness would be its own defect: the same drifted run must pass a
    tolerance wide enough to admit it."""
    db = workspace / "wide.db"
    _seed(workspace, db, 5)

    exit_code, _ = _run(
        workspace,
        "drifted",
        "--db-path",
        str(db),
        "--compare-to-baseline",
        "--baseline-tolerance",
        "100000",
    )
    assert exit_code == 0


def test_the_current_run_is_not_part_of_its_own_baseline(workspace):
    """The one-run window is the case that exposes it. Comparing a run against
    itself yields a 0% delta; the true delta here is roughly +24,950%."""
    db = workspace / "window1.db"
    _seed(workspace, db, 1)

    exit_code, output = _run(
        workspace,
        "drifted",
        "--db-path",
        str(db),
        "--compare-to-baseline",
        "--baseline-runs",
        "1",
        "--baseline-tolerance",
        "5",
    )
    assert exit_code == 3, "a one-run baseline compared the run against itself"
    assert "Baseline=1.0000" in output, output[-700:]
    assert "+0.00%" not in output


def test_comparison_without_storing_leaves_history_untouched(workspace):
    """`--compare-to-baseline` reads history; only `--store-results` writes it.
    If comparison also wrote, every check would move the baseline it just used."""
    db = workspace / "readonly.db"
    _seed(workspace, db, 3)

    _run(
        workspace,
        "drifted",
        "--db-path",
        str(db),
        "--compare-to-baseline",
        "--baseline-tolerance",
        "5",
    )
    with closing(sqlite3.connect(db)) as connection:
        stored = connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    assert stored == 3, f"comparison wrote to history: {stored} runs"


def test_the_baseline_rolls_when_a_drifted_run_is_stored(workspace):
    """Documented, not a defect. A stored drifted run becomes history, so an
    identical second run is no longer anomalous. Met by accident this reads as
    the tolerance failing to fire."""
    db = workspace / "rolling.db"
    _seed(workspace, db, 1)

    first, _ = _run(
        workspace,
        "drifted",
        "--db-path",
        str(db),
        "--store-results",
        "--compare-to-baseline",
        "--baseline-runs",
        "1",
        "--baseline-tolerance",
        "5",
    )
    second, _ = _run(
        workspace,
        "drifted",
        "--db-path",
        str(db),
        "--compare-to-baseline",
        "--baseline-runs",
        "1",
        "--baseline-tolerance",
        "5",
    )
    assert first == 3, "the first drifted run should exceed the tolerance"
    assert second == 0, (
        "after storing the drifted run it is the baseline, so an identical run "
        "is not a deviation"
    )
