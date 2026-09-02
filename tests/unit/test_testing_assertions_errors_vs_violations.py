"""`heldtospec.testing`'s assertions treated violations as the only failure channel.

`assert_no_errors` asserted `result.passed`, and `passed` is about *thresholds*.
So a clean run whose data merely broke a gate was reported as having errors, and
a run that genuinely failed to evaluate came back with a message contradicting
itself:

    threshold violation run: passed=False violations=1
      assert_no_errors -> AssertionError: Expected no errors but got violations:
                          [{'metric': 'column_null_percentage'...

    setup-error run: passed=False violations=0 exit=4
      assert_no_errors -> AssertionError: Expected no errors but got violations: []
      assert_validation_failed -> AssertionError: Expected violations but got none

These are the helpers plugin authors are told to use, so the conflation shows up
in third-party test suites.
"""

import pathlib

import polars as pl
import pytest

import heldtospec
from heldtospec.metric_loader import discover_and_load_all_metrics
from heldtospec.metric_result import MetricResult
from heldtospec.testing.assertions import (
    assert_no_errors,
    assert_validation_failed,
    assert_validation_passed,
)


@pytest.fixture
def data(tmp_path):
    discover_and_load_all_metrics()
    csv = tmp_path / "x.csv"
    pl.DataFrame({"amount": [1.0, None, 3.0]}).write_csv(csv)
    return csv


def _config(tmp_path: pathlib.Path, csv: pathlib.Path, name: str, body: str):
    path = tmp_path / name
    path.write_text(
        f"sources:\n  - name: s\n    files: [{{alias: main, path: {csv}}}]\n"
        f"validate:\n  - name: t\n    dataset: s\n{body}",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def violation_only(tmp_path, data):
    """Nothing errored; the data simply broke a threshold."""
    return heldtospec.validate(
        _config(
            tmp_path,
            data,
            "viol.yaml",
            "    scope: each_column\n"
            "    columns: {amount: [column_null_percentage]}\n"
            "    column_thresholds: {amount: {column_null_percentage: {max: 0}}}\n",
        )
    )


@pytest.fixture
def setup_error(tmp_path, data, monkeypatch):
    """Return a metric failure with zero threshold violations."""
    from heldtospec.evaluator import EVALUATION_HANDLERS

    def fail_metric(*_args, **_kwargs):
        return [
            {
                "column": "N/A_SLICE_AGGREGATE",
                "metric": "broken_metric",
                "value": "ERROR: deliberate test failure",
                "error": "deliberate test failure",
            }
        ]

    monkeypatch.setitem(EVALUATION_HANDLERS, "table", fail_metric)
    return heldtospec.validate(
        _config(
            tmp_path,
            data,
            "err.yaml",
            "    scope: table\n    checks: [row_count]\n",
        )
    )


@pytest.fixture
def clean(tmp_path, data):
    return heldtospec.validate(
        _config(
            tmp_path,
            data,
            "ok.yaml",
            "    scope: each_column\n    columns: {amount: [column_null_percentage]}\n",
        )
    )


class TestAViolationIsNotAnError:
    def test_a_threshold_violation_does_not_count_as_an_error(self, violation_only):
        assert not violation_only.passed and violation_only.violations
        assert_no_errors(violation_only)  # must not raise

    def test_it_is_still_a_failed_validation(self, violation_only):
        assert_validation_failed(violation_only)

    def test_the_expected_count_still_works(self, violation_only):
        assert_validation_failed(violation_only, expected_violation_count=1)

    def test_a_wrong_expected_count_is_still_caught(self, violation_only):
        with pytest.raises(AssertionError, match="violations"):
            assert_validation_failed(violation_only, expected_violation_count=99)


class TestAnErrorIsNotAViolation:
    def test_a_real_error_is_reported_as_an_error(self, setup_error):
        assert setup_error.violations == []
        with pytest.raises(AssertionError, match="Expected no errors"):
            assert_no_errors(setup_error)

    def test_the_message_names_the_offending_row(self, setup_error):
        """It used to say "got violations: []" - true, and useless."""
        with pytest.raises(AssertionError) as exc:
            assert_no_errors(setup_error)
        assert "broken_metric" in str(exc.value)

    def test_a_failure_without_violations_can_be_asserted(self, setup_error):
        """This raised "Expected violations but got none" on an exit-4 run."""
        assert_validation_failed(setup_error)


class TestACleanRun:
    def test_it_has_no_errors(self, clean):
        assert_no_errors(clean)

    def test_it_passes(self, clean):
        assert_validation_passed(clean)

    def test_it_cannot_be_asserted_to_have_failed(self, clean):
        """The guard against fixing this by making the assertions toothless."""
        with pytest.raises(AssertionError, match="but it passed"):
            assert_validation_failed(clean)


class TestMetricResultsAreUnaffected:
    def test_no_error(self):
        assert_no_errors(MetricResult(value=1.0))

    def test_an_error_still_raises(self):
        with pytest.raises(AssertionError, match="Expected no error"):
            assert_no_errors(MetricResult(value=None, error="boom"))

    def test_an_unsupported_type_is_refused(self):
        with pytest.raises(TypeError, match="Unsupported result type"):
            assert_no_errors(object())

    def test_a_none_metric_value_can_be_asserted(self):
        from heldtospec.testing.assertions import assert_metric_result

        assert_metric_result(MetricResult(value=None), expected_value=None)
