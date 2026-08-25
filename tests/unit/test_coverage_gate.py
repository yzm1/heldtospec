"""The coverage gate separately enforces overall, core-line, and core-branch."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "check_coverage.py"
SPEC = importlib.util.spec_from_file_location("check_coverage", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
GATE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(GATE)


def _summary(lines, statements, branches, branch_total):
    return {
        "covered_lines": lines,
        "num_statements": statements,
        "covered_branches": branches,
        "num_branches": branch_total,
    }


def _report(core_summary, total_summary=None):
    return {
        "files": {"core.py": {"summary": core_summary}},
        "totals": total_summary or core_summary,
    }


def test_all_three_thresholds_are_measured_independently():
    metrics, failures = GATE.evaluate_coverage(
        _report(
            _summary(90, 100, 85, 100),
            _summary(80, 100, 80, 100),
        ),
        core_files=("core.py",),
    )

    assert metrics == {"overall": 80, "core_line": 90, "core_branch": 85}
    assert failures == []


@pytest.mark.parametrize(
    ("summary", "totals", "failure"),
    [
        (_summary(89, 100, 85, 100), None, "core line"),
        (_summary(90, 100, 84, 100), None, "core branch"),
        (_summary(90, 100, 85, 100), _summary(79, 100, 79, 100), "overall"),
    ],
)
def test_each_threshold_can_fail_the_gate(summary, totals, failure):
    _metrics, failures = GATE.evaluate_coverage(
        _report(summary, totals),
        core_files=("core.py",),
    )

    assert any(message.startswith(failure) for message in failures)


def test_a_missing_core_file_is_an_invalid_report_not_zero_coverage():
    with pytest.raises(GATE.CoverageReportError, match="missing.*core.py"):
        GATE.evaluate_coverage(
            {"files": {}, "totals": _summary(0, 0, 0, 0)},
            core_files=("core.py",),
        )


def test_impossible_counts_are_rejected():
    with pytest.raises(GATE.CoverageReportError, match="more lines"):
        GATE.evaluate_coverage(
            _report(_summary(101, 100, 0, 0)),
            core_files=("core.py",),
        )


# `test_a_missing_core_file_is_an_invalid_report_not_zero_coverage` above draws
# the right line: absent data is an invalid report, not a measurement. These pin
# where that principle stops short — `_percentage` returns 100.0 when the total
# is zero, so *absent* data reads as *perfect* rather than as absent.


def test_a_file_with_no_branches_scores_full_branch_coverage():
    """Defensible on its own: a file with no branch to take has taken them all.
    Pinned because it is the mechanism the next two tests are about."""
    metrics, failures = GATE.evaluate_coverage(
        _report(_summary(100, 100, 0, 0)), core_files=("core.py",)
    )
    assert metrics["core_branch"] == 100.0
    assert not failures


def test_absent_branch_data_reads_as_perfect_branch_coverage():
    """The hazard. CI passes `--cov-branch`, so real reports carry branch
    counts. Drop that one flag - a single token in ci.yml - and every report has
    `num_branches == 0`, the core-branch gate reports 100.00% and passes, while
    the other two gates keep working and disguise it.

    Asserted as the current behaviour, not endorsed. If the gate is changed to
    fail closed when the core set has statements but no branches, this test
    should be inverted rather than deleted.
    """
    metrics, failures = GATE.evaluate_coverage(
        _report(_summary(50, 100, 0, 0)), core_files=("core.py",)
    )
    assert metrics["core_branch"] == 100.0
    assert not any("branch" in failure for failure in failures)
    # The other two gates still fire, which is why this is a narrow hazard
    # rather than an open door.
    assert any("core line" in failure for failure in failures)
    assert any("overall" in failure for failure in failures)


def test_a_report_measuring_nothing_passes_every_threshold():
    """The widest form: zero statements and zero branches everywhere scores
    100.00% on all three gates and exits 0. Reaching it requires the core files
    to be present but empty, which real source files are not - so it is recorded
    as the boundary of the same defect, not as a live escape."""
    metrics, failures = GATE.evaluate_coverage(
        _report(_summary(0, 0, 0, 0)), core_files=("core.py",)
    )
    assert metrics == {"overall": 100.0, "core_line": 100.0, "core_branch": 100.0}
    assert not failures
