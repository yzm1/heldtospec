"""Durations the runner reports, and the tolerance it compares against.

`cli/runner.py` is the third of the modules that decide a verdict and the last
to be measured: 59 of 77 operator mutants died against its existing tests. Two
clusters of survivors are covered here.

**Duration.** The runner computes elapsed time in four places as
`(time.perf_counter() - started_at)`, and every arithmetic mutant on those
lived. `perf_counter` returns seconds from an arbitrary origin, so turning the
subtraction into addition yields the *sum of two timestamps* -- a plausible
looking positive float, often in the millions, written into the result envelope
and into stored history. Nothing asserted the number was a duration rather than
merely a number.

**Tolerance.** `--baseline-tolerance` accepts a change up to and including its
value; `absolute_change <= tolerance` narrowed to `<` turns a change of exactly
the tolerance into a violation. It is the same boundary the threshold
comparisons had, in the other place a bound is applied, and it was equally
unpinned.

One survivor here is equivalent and worth naming, because it looks like the
bool guard that mattered in `validation/thresholds.py` and is not:

    if isinstance(val, (int, float)) and not isinstance(val, bool):
        val_float = float(val)
    elif val is not None:
        try:
            val_float = float(val)

Both branches end in `float(val)`, so routing a boolean down the second one
produces the same 1.0 the first would. In `thresholds.py` the equivalent guard
decides whether a value is *comparable to a bound*, and there the two paths
diverge; here they converge, and no input can tell the spellings apart.
"""

from __future__ import annotations

import time

import polars as pl
import pytest

from heldtospec.cli import runner
from heldtospec.errors import ExitCode

FRAME = pl.DataFrame(
    {"metric": ["row_count"], "value": [3.0], "status": ["pass"], "column": [None]}
)


def test_a_reported_duration_is_an_elapsed_time():
    """A subtraction turned into an addition gives the sum of two clock
    readings: positive, plausible, and about fifty years off."""
    started = time.perf_counter()

    result = runner._build_public_result(FRAME, ExitCode.SUCCESS, [], None, [], started)

    duration = result.metadata["duration_seconds"]
    assert 0.0 <= duration < 60.0, (
        f"a run of a one-row frame reported {duration} seconds; that is a sum "
        "of timestamps, not an elapsed time"
    )


def _observation(change: float):
    """Stand in for a history lookup, which needs a populated store."""
    return ("row_count moved", "c", change)


@pytest.mark.parametrize("change", [1.0, 0.5, 0.0])
def test_a_change_within_tolerance_is_not_a_violation(change: float, monkeypatch):
    """Exactly at the tolerance is within it -- that is what `<=` says."""
    monkeypatch.setattr(
        runner,
        "_baseline_observation",
        lambda record, store, runs: _observation(change),
    )
    violations: list = []

    _frame, exit_code, _store = runner._apply_baseline_comparison(
        FRAME,
        [{"metric": "row_count", "column": "c"}],
        violations,
        ExitCode.SUCCESS,
        enabled=True,
        db_path=":memory:",
        baseline_runs=3,
        tolerance=1.0,
    )

    assert violations == [], (
        f"a change of {change} against a tolerance of 1.0 was reported as a "
        f"violation: {violations}"
    )
    assert exit_code == ExitCode.SUCCESS


def test_a_change_past_tolerance_is_a_violation(monkeypatch):
    """The other side, so the tests above cannot pass on a comparison that
    never fires."""
    monkeypatch.setattr(
        runner, "_baseline_observation", lambda record, store, runs: _observation(1.5)
    )
    violations: list = []

    _frame, exit_code, _store = runner._apply_baseline_comparison(
        FRAME,
        [{"metric": "row_count", "column": "c"}],
        violations,
        ExitCode.SUCCESS,
        enabled=True,
        db_path=":memory:",
        baseline_runs=3,
        tolerance=1.0,
    )

    assert len(violations) == 1, violations
    assert exit_code == ExitCode.THRESHOLD_VIOLATION


def test_a_stored_run_records_the_duration_in_milliseconds(tmp_path):
    """`duration_ms=int(float(metadata["duration_seconds"]) * 1000)`.

    History is what `--compare-to-baseline` reads, so a duration stored wrong
    is a wrong number in every later comparison. Dividing instead of
    multiplying turns 1.5 seconds into 0 milliseconds, and nothing read the
    stored value back.
    """
    from heldtospec.api import ValidationResult
    from heldtospec.history import ResultStore

    frame = pl.DataFrame(
        {
            "task_name": ["t"],
            "metric": ["row_count"],
            "column": [None],
            "value": [3.0],
            "status": ["pass"],
        }
    )
    result = ValidationResult(results=frame, exit_code=ExitCode.SUCCESS)
    result.metadata["duration_seconds"] = 1.5
    store = ResultStore(str(tmp_path / "history.db"))

    rows = runner._persist_history(result, store)

    assert rows == 1
    stored = store.get_run(str(result.metadata["run_id"]))
    assert stored is not None
    assert stored.duration_ms == 1500, (
        f"1.5 seconds was stored as {stored.duration_ms} milliseconds"
    )


class _NoHooks:
    """The smallest object `_complete_run` needs: something with a hook manager."""

    class _Manager:
        def on_pipeline_end(self, result: object) -> None:
            return None

    hook_manager = _Manager()


def test_the_health_endpoint_reports_an_elapsed_time():
    """`health.record_run_complete(duration_ms=(perf_counter() - started) * 1000)`.

    This is what `/metrics` serves as `last_run_duration_ms`, so an operator
    watching a deployment reads it. Both arithmetic mutants on it lived: the
    subtraction reversed gives the sum of two clock readings, and the
    multiplication turned into division gives microseconds labelled as
    milliseconds. Nothing had read the recorded value back.
    """
    from heldtospec.api import ValidationResult
    from heldtospec.health import HealthStatus

    result = ValidationResult(results=FRAME, exit_code=ExitCode.SUCCESS)
    health = HealthStatus()
    # Backdating the start is what pins the *unit*. A bare `perf_counter()`
    # gives an elapsed time near zero, and near zero divided by a thousand is
    # still near zero -- so a range check alone cannot tell milliseconds from
    # seconds, and the `* 1000` mutant survived one.
    elapsed_seconds = 0.05
    started = time.perf_counter() - elapsed_seconds

    runner._complete_run(result, [], health, _NoHooks(), started)

    metrics = health.get_status_dict()["metrics"]
    assert metrics["run_count"] == 1
    duration = metrics["last_run_duration_ms"]
    assert 40.0 <= duration < 60_000.0, (
        f"{elapsed_seconds}s elapsed and {duration} was recorded; in "
        "milliseconds that should be about 50, so this is either seconds, "
        "microseconds, or a sum of two clock readings"
    )
