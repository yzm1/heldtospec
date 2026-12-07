"""`watch run` must not report a clean bill for checks it never made.

A baseline below the detection minimum is skipped, and the run then printed
"No anomalies detected" -- a different statement from the truth, which is that
nothing was compared.

The two minimums are separate settings and the documented workflow set them
against each other: `watch learn --min-samples 2`, the example in
ANOMALY_DETECTION.md, records a baseline from as few as two runs, while
`watch run` skips any baseline below `min_samples`, which defaults to 10. So
following the documentation produced an all-clear from a detector that had
compared nothing -- on a row count 200 standard deviations from its baseline.

For a monitoring tool that is the worst possible failure: not a missed
anomaly, but a confident report that there was none.
"""

from __future__ import annotations

import json
import subprocess
import sys

import polars as pl
import pytest

from tests.conftest import isolated_env

STABLE = [100, 102, 98, 101, 99, 103, 97, 100, 101, 99, 100, 102]


@pytest.fixture
def workspace(tmp_path):
    (tmp_path / "c.yaml").write_text(
        "sources: [{name: s, files: [{alias: m, path: d.csv}]}]\n"
        "validate: [{name: t, dataset: s, scope: table, checks: [row_count]}]\n"
    )
    (tmp_path / "history").mkdir()
    return tmp_path


def _run(workspace, *args):
    return subprocess.run(
        [sys.executable, "-m", "heldtospec", *args],
        capture_output=True,
        text=True,
        cwd=workspace,
        env=isolated_env(HELDTOSPEC_LOG_LEVEL="CRITICAL"),
        timeout=600,
    )


def _record(workspace, counts):
    for index, count in enumerate(counts, start=1):
        pl.DataFrame({"a": list(range(count))}).write_csv(workspace / "d.csv")
        _run(
            workspace,
            "-c",
            "c.yaml",
            "--format",
            "json",
            "--out",
            f"history/run-{index}.json",
        )
    learned = _run(
        workspace, "watch", "learn", "--history-dir", "history", "--min-samples", "2"
    )
    assert learned.returncode == 0, learned.stderr
    stored = list((workspace / ".heldtospec" / "baselines").glob("*.json"))
    assert stored, "no baseline was written; the rest of this proves nothing"
    held = json.loads(stored[0].read_text())
    return next(iter(held.values()))["stats"]["sample_count"]


def _detect(workspace, rows):
    pl.DataFrame({"a": list(range(rows))}).write_csv(workspace / "d.csv")
    return _run(workspace, "watch", "run", "-c", "c.yaml")


def test_a_baseline_below_the_minimum_is_reported_as_unchecked(workspace):
    """Eight samples, a detection minimum of ten, and a row count 200 standard
    deviations out. The honest answer is that nothing was compared."""
    assert _record(workspace, STABLE[:8]) == 8

    completed = _detect(workspace, 500)

    assert "Nothing was checked" in completed.stdout, completed.stdout

    # Matched as the phrases that carry the numbers, not as the digits. The
    # run prints a results table over 500 rows, so `"8" in stdout` and
    # `"10" in stdout` are true of almost any output -- including one that
    # reported the wrong figures, or none at all. The digit has to be read in
    # the sentence that explains it.
    assert "below the 10-sample minimum" in completed.stdout, (
        "say what is required, in the sentence that explains it:\n" + completed.stdout
    )
    assert "the smallest has 8" in completed.stdout, (
        "say how short the baseline is:\n" + completed.stdout
    )
    assert "No anomalies detected" not in completed.stdout, (
        "a clean bill for a check that never ran:\n" + completed.stdout
    )


def test_an_adequate_baseline_still_detects(workspace):
    """The fix must not silence detection where it does work."""
    assert _record(workspace, STABLE) == 12

    completed = _detect(workspace, 500)

    assert "Detected 1 anomalies" in completed.stdout, completed.stdout
    assert completed.returncode == 1


def test_an_adequate_baseline_still_passes_normal_data(workspace):
    _record(workspace, STABLE)

    completed = _detect(workspace, 101)

    assert "No anomalies detected" in completed.stdout, completed.stdout
    assert "Nothing was checked" not in completed.stdout
    assert completed.returncode == 0


def test_the_three_outcomes_are_distinguishable(workspace):
    """Anomaly, clean, and not-checked must read differently, because a
    monitoring tool that conflates the last two is worse than one that says
    nothing at all."""
    _record(workspace, STABLE[:8])
    unchecked = _detect(workspace, 500).stdout

    other = workspace / "again"
    other.mkdir()
    (other / "c.yaml").write_text((workspace / "c.yaml").read_text())
    (other / "history").mkdir()
    _record(other, STABLE)
    anomalous = _detect(other, 500).stdout
    clean = _detect(other, 101).stdout

    assert unchecked != clean
    assert anomalous != clean
    assert unchecked != anomalous
