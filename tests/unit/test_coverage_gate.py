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
