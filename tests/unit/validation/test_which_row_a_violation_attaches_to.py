"""What the diagnostic report says happened, and to which metric.

`convert_to_report` turns a results frame and a list of violations into the
report the YAML and JUnit renderers print. `validation/converter.py` measured
13 of 26 -- half its mutants survived -- and the strategy document already
names its failure mode: "reading a column that does not exist and defaulting
silently -- this happened, twice."

The survivors are the three decisions the conversion makes.

**Which row each violation belongs to.** Violations arrive as a flat list with
no row index, so each is matched back by metric, column and value together.
Loosening that conjunction attaches the first violation to the first row that
shares any one of the three -- a threshold breach on `total` reported against
`quantity`, with the other column's number beside it. The report is internally
consistent and points at the wrong column.

**Whether a metric failed, errored or was skipped.** A metric can be an error
three ways: an explicit message, a value beginning `ERROR:`, or a sentinel
name ending `_ERROR`. Those are alternatives, and requiring all three at once
turns every error into a pass. Skipped is the near neighbour -- a null value
with no message -- and the guard separating them inverts cleanly, swapping the
two.

**Whether the run failed at all.** `failed if (failed_count > 0 or
error_count > 0) else passed`. Requiring both means a run with threshold
violations and no errors reports **passed**, which is the single worst
sentence this file can produce: a report that contradicts its own metric list,
and the one a CI job reads.

Each is asserted at the boundary that separates it from its neighbour rather
than on an obviously-failing run, because a report with everything wrong is
not the failure mode -- a report with one thing wrong and the rest right is.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.errors import ExitCode
from heldtospec.validation.converter import convert_to_report
from heldtospec.validation.thresholds import ThresholdViolation


def _row(metric: str, column: str | None, value, error: str | None = None) -> dict:
    return {
        "metric": metric,
        "column": column,
        "value": value,
        "source": "orders",
        "duration_ms": 1.0,
        "error": error,
    }


def _report(rows: list[dict], violations=(), code=ExitCode.SUCCESS):
    return convert_to_report(pl.DataFrame(rows), list(violations), int(code))


class TestWhichRowAViolationAttachesTo:
    """Matched by metric, column and value -- all three."""

    ROWS = [
        _row("column_mean", "quantity", "5.0"),
        _row("column_mean", "total", "9.0"),
    ]
    BREACH = ThresholdViolation(
        metric="column_mean",
        column="total",
        value=9.0,
        threshold_type="min",
        threshold=10.0,
    )

    def test_only_the_matching_row_fails(self):
        report = _report(self.ROWS, [self.BREACH], ExitCode.THRESHOLD_VIOLATION)
        by_column = {m.column: m.status for m in report.metrics}

        assert by_column == {"total": "failed", "quantity": "passed"}

    def test_the_two_rows_share_a_metric_name(self):
        """Non-vacuity: the rows must differ only in the column and value, or
        matching on the metric alone would already be enough."""
        assert len({row["metric"] for row in self.ROWS}) == 1

    def test_a_violation_for_an_absent_column_matches_nothing(self):
        orphan = ThresholdViolation(
            metric="column_mean",
            column="not_a_column",
            value=9.0,
            threshold_type="min",
            threshold=10.0,
        )

        report = _report(self.ROWS, [orphan], ExitCode.THRESHOLD_VIOLATION)

        assert all(m.status == "passed" for m in report.metrics)

    def test_a_violation_for_a_different_value_matches_nothing(self):
        """The third clause. Two rows can share a metric and a column across
        scopes or slices, and the value is what separates them."""
        stale = ThresholdViolation(
            metric="column_mean",
            column="total",
            value=999.0,
            threshold_type="min",
            threshold=10.0,
        )

        report = _report(self.ROWS, [stale], ExitCode.THRESHOLD_VIOLATION)

        assert all(m.status == "passed" for m in report.metrics)

    def test_the_matched_row_carries_the_threshold_it_broke(self):
        report = _report(self.ROWS, [self.BREACH], ExitCode.THRESHOLD_VIOLATION)
        failed = next(m for m in report.metrics if m.status == "failed")

        assert failed.expected == {"operator": "min", "value": 10.0}

    def test_a_string_row_matches_a_numeric_violation(self):
        """The frame stores values as text and `ThresholdViolation` stores
        floats, so the comparison falls back to a numeric one. Without it
        every violation would go unmatched and every breach report as passed."""
        rows = [_row("column_mean", "total", "5.0")]
        breach = ThresholdViolation(
            metric="column_mean",
            column="total",
            value=5.0,
            threshold_type="min",
            threshold=10.0,
        )

        report = _report(rows, [breach], ExitCode.THRESHOLD_VIOLATION)

        assert report.metrics[0].status == "failed"

    def test_but_a_different_number_written_as_text_does_not(self):
        """Non-vacuity for the fallback: it must compare, not accept."""
        rows = [_row("column_mean", "total", "5.0")]
        breach = ThresholdViolation(
            metric="column_mean",
            column="total",
            value=6.0,
            threshold_type="min",
            threshold=10.0,
        )

        assert _report(rows, [breach], ExitCode.THRESHOLD_VIOLATION).metrics[
            0
        ].status == ("passed")


class TestAValueThatIsNotANumberAtAll:
    """The last fallback, for the metrics that do not return numbers.

    `ThresholdViolation.value` is documented as "usually a number" -- a
    pluggable validator can fail on a schema-drift payload or a JSON blob, and
    that verdict has to be representable or it gets dropped. So the comparison
    falls through to text when neither side converts, and that fallback is the
    only thing standing between two unrelated non-numeric results.

    Inverted, it matches every pair of *different* text values and rejects
    identical ones -- so a drift report about a removed column would be
    attributed to a violation about an added one, and the row that genuinely
    breached would pass.
    """

    @staticmethod
    def _drift(value: str) -> dict:
        return _row("schema_drift", "payload", value)

    @staticmethod
    def _breach(value: str) -> ThresholdViolation:
        return ThresholdViolation(
            metric="schema_drift",
            column="payload",
            value=value,
            threshold_type="max",
            threshold="none",
        )

    def test_the_same_text_matches(self):
        report = _report(
            [self._drift("added: email")],
            [self._breach("added: email")],
            ExitCode.THRESHOLD_VIOLATION,
        )

        assert report.metrics[0].status == "failed"

    def test_different_text_does_not(self):
        report = _report(
            [self._drift("removed: id")],
            [self._breach("added: email")],
            ExitCode.THRESHOLD_VIOLATION,
        )

        assert report.metrics[0].status == "passed", (
            "a drift report about one change was attributed to a violation "
            "about another"
        )

    def test_neither_side_is_a_number(self):
        """Non-vacuity: if either converted, the numeric branch above would
        decide it and this fallback would never run."""
        for text in ("added: email", "removed: id"):
            with pytest.raises(ValueError):
                float(text)


class TestFailedErroredOrSkipped:
    """Three outcomes a metric row can have, and the guards between them."""

    def test_a_null_value_with_no_message_is_skipped(self):
        report = _report([_row("m", None, None)])

        assert report.metrics[0].status == "skipped"
        assert report.summary.skipped == 1

    def test_a_null_value_with_a_message_is_an_error(self):
        """The neighbour. Inverting the guard swaps the two, and a metric that
        failed to run is reported as one deliberately not run."""
        report = _report([_row("m", None, None, error="column not found")])

        assert report.metrics[0].status == "error"
        assert report.summary.error == 1

    @pytest.mark.parametrize(
        ("label", "row"),
        [
            ("an explicit message", _row("m", None, "1", error="boom")),
            ("a value prefixed ERROR:", _row("m", None, "ERROR: bad cast")),
            ("a sentinel metric name", _row("m_ERROR", None, "1")),
        ],
    )
    def test_each_way_of_being_an_error_is_enough_on_its_own(self, label, row):
        """Three alternatives. Requiring all three at once turns every error
        into a pass, which is the direction that loses the report."""
        assert _report([row]).metrics[0].status == "error", label

    def test_a_plain_row_is_none_of_them(self):
        """Non-vacuity: the three rows above must be detected by what makes
        them errors, not by everything being an error."""
        report = _report([_row("m", None, "1")])

        assert report.metrics[0].status == "passed"

    def test_the_error_message_prefers_the_explicit_one(self):
        report = _report(
            [_row("m", None, "ERROR: from the value", error="from the field")]
        )

        assert report.metrics[0].message == "from the field"

    def test_and_falls_back_to_the_value(self):
        report = _report([_row("m", None, "ERROR: from the value")])

        assert "from the value" in report.metrics[0].message


class TestWhetherTheRunFailed:
    """The summary line a CI job reads."""

    PASSING = [_row("m", None, "1")]

    def test_a_clean_run_passes(self):
        assert _report(self.PASSING).summary.status == "passed"

    def test_a_run_with_a_violation_fails(self):
        """Requiring *both* a failure and an error means this reports passed
        -- a summary contradicting its own metric list."""
        rows = [_row("column_mean", "total", "9.0")]
        breach = ThresholdViolation(
            metric="column_mean",
            column="total",
            value=9.0,
            threshold_type="min",
            threshold=10.0,
        )

        report = _report(rows, [breach], ExitCode.THRESHOLD_VIOLATION)

        assert report.summary.failed == 1
        assert report.summary.status == "failed"

    def test_a_run_with_only_an_error_fails_too(self):
        """The other alternative, which the same mutation also loses."""
        report = _report([_row("m", None, None, error="boom")])

        assert report.summary.error == 1
        assert report.summary.status == "failed"

    def test_a_run_with_only_skips_still_passes(self):
        """Skipped is not failed. Widening either comparison to `>= 0` makes
        every run fail, including this one."""
        report = _report([_row("m", None, None)])

        assert report.summary.skipped == 1
        assert report.summary.status == "passed"

    def test_the_summary_counts_agree_with_the_metric_list(self):
        """The property that holds however the branches are arranged."""
        rows = [
            _row("a", None, "1"),
            _row("b", None, None),
            _row("c", None, None, error="boom"),
        ]

        report = _report(rows)
        summary = report.summary

        assert summary.total_metrics == len(report.metrics) == 3
        assert (
            summary.passed + summary.failed + summary.error + summary.skipped
            == summary.total_metrics
        )


class TestAnEmptyResultFrame:
    """Nothing measured, and the exit code is all there is to go on."""

    EMPTY = pl.DataFrame(
        {
            "metric": [],
            "column": [],
            "value": [],
            "source": [],
            "duration_ms": [],
        }
    )

    def test_a_successful_empty_run_passes(self):
        report = convert_to_report(self.EMPTY, [], int(ExitCode.SUCCESS))

        assert report.summary.status == "passed"
        assert report.summary.total_metrics == 0

    def test_a_failed_empty_run_does_not(self):
        """An empty frame with a failing exit code is a run that died before
        measuring anything, and reporting it as passed is the same sentence
        this file must never print."""
        report = convert_to_report(self.EMPTY, [], int(ExitCode.DATA_ERROR))

        assert report.summary.status == "failed"

    @pytest.mark.parametrize(
        "code",
        [ExitCode.CONFIG_ERROR, ExitCode.PLUGIN_ERROR, ExitCode.TIMEOUT_ERROR],
        ids=lambda c: c.name,
    )
    def test_every_failing_code_reads_the_same_way(self, code):
        assert convert_to_report(self.EMPTY, [], int(code)).summary.status == "failed"
