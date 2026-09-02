"""What a run reports when checks both fail and break.

Three places derive `THRESHOLD_VIOLATION` from `violations` with three
different conditions -- `evaluator.py`, `pipeline_executor.py` and
`cli/runner.py` -- and nothing asserted that they agree. Comparing them by
reading, they differ in one state: an exit code of SUCCESS alongside error
records. `runner` would report a violation there and `pipeline_executor` would
not, which if reachable would be a run with breached thresholds exiting 0.

It is not reachable. A metric error drives the code to METRIC_ERROR before the
violation check runs, so SUCCESS never coexists with an error record. This
file pins that as behaviour, so the agreement is enforced by something rather
than merely observed once -- consolidating the three into one rule is the
better answer, and this makes it a safe change to attempt later.

The property that matters most for a gate is the last one here: `passed` is
False whenever anything is wrong, whichever code is chosen, and the violations
are reported even when the code names something else.
"""

from __future__ import annotations

import pathlib
import textwrap

import pytest

import heldtospec
from heldtospec import register
from heldtospec.errors import ExitCode

VIOLATING = (
    "  - {name: v, dataset: s, scope: table, checks: [row_count], "
    "thresholds: {row_count: {min: 999}}}\n"
)
ERRORING = (
    "  - {name: e, dataset: s, scope: each_column, "
    "checks: [a_metric_that_breaks_on_purpose]}\n"
)
CLEAN = "  - {name: o, dataset: s, scope: table, checks: [row_count]}\n"


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Register the failing metric for the life of one test only.

    Registered at module scope, it went into the process-global registry at
    collection time and stayed there -- and
    `test_no_metric_silently_excuses_itself_from_the_sweep` walks every
    registered metric and asserts none of them raises on an ordinary frame.
    A metric that exists to raise fails that sweep, in whichever unrelated test
    file happens to share the worker.
    """
    from heldtospec.registry import _REGISTRY

    @register
    def a_metric_that_breaks_on_purpose(lf):
        raise RuntimeError("deliberate failure, to sit beside a real violation")

    (tmp_path / "d.csv").write_text("a\n1\n2\n")
    monkeypatch.chdir(tmp_path)

    def _run(tasks: str):
        pathlib.Path("m.yaml").write_text(
            textwrap.dedent(
                "sources: [{name: s, files: [{alias: m, path: d.csv}]}]\nvalidate:\n"
            )
            + tasks
        )
        return heldtospec.validate("m.yaml")

    try:
        yield _run
    finally:
        _REGISTRY.pop("a_metric_that_breaks_on_purpose", None)


def test_a_clean_run_passes(run):
    result = run(CLEAN)
    assert (result.exit_code, result.passed) == (ExitCode.SUCCESS, True)


def test_a_violation_alone_is_a_threshold_violation(run):
    result = run(VIOLATING)
    assert result.exit_code == ExitCode.THRESHOLD_VIOLATION
    assert len(result.violations) == 1


def test_an_error_alone_is_a_metric_error(run):
    result = run(ERRORING)
    assert result.exit_code == ExitCode.METRIC_ERROR
    assert result.violations == []


def test_an_error_outranks_a_violation(run):
    """A check that could not run is worse news than one that ran and failed:
    the first leaves a question, the second an answer."""
    result = run(VIOLATING + ERRORING)
    assert result.exit_code == ExitCode.METRIC_ERROR


def test_the_violation_is_still_reported_when_the_code_names_the_error(run):
    """Choosing one code must not hide the other finding. A user reading
    `.violations` after a METRIC_ERROR still learns the threshold broke."""
    result = run(VIOLATING + ERRORING)
    assert len(result.violations) == 1
    assert result.violations[0]["metric"] == "row_count"


def test_a_clean_task_alongside_them_changes_nothing(run):
    result = run(VIOLATING + ERRORING + CLEAN)
    assert result.exit_code == ExitCode.METRIC_ERROR
    assert len(result.violations) == 1


@pytest.mark.parametrize(
    "tasks",
    [VIOLATING, ERRORING, VIOLATING + ERRORING, VIOLATING + ERRORING + CLEAN],
    ids=["violation", "error", "both", "both and a clean task"],
)
def test_passed_is_false_whenever_anything_is_wrong(run, tasks):
    """The property a gate actually depends on, asserted across every mix.

    Whichever exit code wins, `passed` must not be True -- that is the one
    answer no combination may get wrong.
    """
    result = run(tasks)
    assert result.passed is False
    assert result.exit_code != ExitCode.SUCCESS


def test_success_never_coexists_with_a_violation(run):
    """The specific state in which the three derivations would disagree.

    If this ever fails, they have started disagreeing and the run reporting
    SUCCESS is the one that is wrong.
    """
    for tasks in (CLEAN, VIOLATING, ERRORING, VIOLATING + ERRORING):
        result = run(tasks)
        if result.exit_code == ExitCode.SUCCESS:
            assert not result.violations, (
                f"a run exited 0 with violations recorded: {result.violations}"
            )
