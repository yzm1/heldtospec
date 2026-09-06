"""`heldtospec.testing` is public API, and nothing tested it.

The package exports twenty-five names for plugin authors to test their own
plugins with, and carried a reach of **0**: no test in this repository named
it. That is the worst place in the tree for an untested module, because the
failure mode is not "our suite goes red". It is *other people's suites going
green* while holding nothing -- an `assert_validation_failed` that accepts a
passing result would be silently load-bearing in every downstream project
that trusted it.

So each assertion is checked in both directions: it accepts what it should,
**and refuses what it should**. A one-sided check on an assertion helper is
circular -- it asserts that the assertion does not raise, which is what a
function body of `pass` also does.

One real defect came out of writing these. `assert_dataframe_equals` accepts
and documents `check_column_order`, applies it to its own column comparison,
and then hands the frames to Polars' `assert_frame_equal`, which enforces
column order regardless. A caller who reordered a `select()` and passed
`check_column_order=False` got the comparison they asked for, followed by a
failure they could not switch off whose message contradicted the argument
they had just passed. The flag is now forwarded.

19 of the module's 20 mutants die to this file. The survivor is equivalent:
`_error_rows` guards on `frame is None or frame.height == 0` before calling
`to_dicts()`, and narrowing that to `and` changes nothing, because the only
case it newly admits is an empty frame -- whose `to_dicts()` returns `[]`,
which is what the guard returned. `None` stays guarded either way, since
`getattr(None, "height", 0) == 0` holds. It is a short-circuit, not a
decision.
"""

from __future__ import annotations

import polars as pl
import pytest

from heldtospec.api import ValidationResult
from heldtospec.errors import ExitCode
from heldtospec.metric_result import MetricResult
from heldtospec.testing import (
    assert_dataframe_equals,
    assert_metric_result,
    assert_no_errors,
    assert_validation_failed,
    assert_validation_passed,
)

CLEAN_ROWS = pl.DataFrame({"metric": ["row_count"], "value": [100.0], "error": [None]})
ERROR_ROWS = pl.DataFrame({"metric": ["row_count"], "value": [None], "error": ["boom"]})


def _result(frame=CLEAN_ROWS, **overrides) -> ValidationResult:
    return ValidationResult(results=frame, **overrides)


class TestAssertingThatAValidationPassed:
    def test_a_successful_run_is_accepted(self):
        assert assert_validation_passed(_result()) is None

    def test_a_threshold_violation_is_refused(self):
        """The direction that matters. An assertion helper that never raises
        is indistinguishable from `pass`."""
        failing = _result(
            violations=[{"metric": "row_count"}],
            exit_code=ExitCode.THRESHOLD_VIOLATION,
        )

        with pytest.raises(AssertionError) as raised:
            assert_validation_passed(failing)

        assert "row_count" in str(raised.value)

    def test_something_that_is_not_a_validation_result_is_refused(self):
        with pytest.raises(AssertionError):
            assert_validation_passed(object())  # type: ignore[arg-type]


class TestAssertingThatAValidationFailed:
    def test_a_threshold_violation_is_accepted(self):
        assert (
            assert_validation_failed(
                _result(
                    violations=[{"metric": "row_count"}, {"metric": "null_pct"}],
                    exit_code=ExitCode.THRESHOLD_VIOLATION,
                ),
                expected_violation_count=2,
            )
            is None
        )

    def test_a_passing_run_is_refused(self):
        with pytest.raises(AssertionError):
            assert_validation_failed(_result())

    def test_a_run_that_failed_without_violations_is_accepted(self):
        """A metric that raised fails the run through the error channel and
        reports no violations at all. Requiring a violation here made that
        kind of failure impossible to assert."""
        assert (
            assert_validation_failed(
                _result(ERROR_ROWS, exit_code=ExitCode.METRIC_ERROR)
            )
            is None
        )

    def test_a_failing_exit_code_with_neither_is_refused(self):
        """Non-vacuity for the case above: the helper accepts an error row,
        not merely a non-zero exit code. A run reporting a failure it cannot
        point at is a result worth failing on."""
        with pytest.raises(AssertionError) as raised:
            assert_validation_failed(
                _result(CLEAN_ROWS, exit_code=ExitCode.METRIC_ERROR)
            )

        assert "neither" in str(raised.value)

    def test_the_wrong_violation_count_is_refused(self):
        with pytest.raises(AssertionError) as raised:
            assert_validation_failed(
                _result(
                    violations=[{"metric": "row_count"}],
                    exit_code=ExitCode.THRESHOLD_VIOLATION,
                ),
                expected_violation_count=2,
            )

        assert "got 1" in str(raised.value)


class TestAssertingThatAResultHasNoErrors:
    def test_a_clean_validation_has_none(self):
        assert assert_no_errors(_result()) is None

    def test_a_threshold_violation_is_not_an_error(self):
        """`passed` is about thresholds; errors live in the results frame.
        A run whose data merely broke a gate evaluated perfectly well."""
        assert (
            assert_no_errors(
                _result(
                    violations=[{"metric": "row_count"}],
                    exit_code=ExitCode.THRESHOLD_VIOLATION,
                )
            )
            is None
        )

    def test_an_error_row_is_an_error(self):
        with pytest.raises(AssertionError) as raised:
            assert_no_errors(_result(ERROR_ROWS, exit_code=ExitCode.METRIC_ERROR))

        assert "boom" in str(raised.value)

    def test_a_metric_result_carrying_an_error_is_refused(self):
        with pytest.raises(AssertionError):
            assert_no_errors(MetricResult(value=None, error="boom"))

    def test_a_clean_metric_result_is_accepted(self):
        assert assert_no_errors(MetricResult(value=1.0)) is None

    def test_an_unsupported_type_is_a_type_error_not_a_failure(self):
        """Distinct from an assertion failure on purpose: passing the wrong
        object is the caller's mistake, not the subject's."""
        with pytest.raises(TypeError):
            assert_no_errors("not a result")  # type: ignore[arg-type]


class TestAssertingAMetricResult:
    def test_a_matching_value_is_accepted(self):
        assert (
            assert_metric_result(MetricResult(value=100.0), expected_value=100.0)
            is None
        )

    def test_a_differing_value_is_refused(self):
        with pytest.raises(AssertionError) as raised:
            assert_metric_result(MetricResult(value=100.0), expected_value=42.0)

        assert "42.0" in str(raised.value)

    def test_an_expected_value_of_none_is_still_checked(self):
        """`None` is a legitimate metric value, so it cannot double as the
        sentinel for 'no expectation given' -- the helper uses a private
        sentinel for that. A result of 0.0 must not satisfy an expectation
        of `None`."""
        assert (
            assert_metric_result(MetricResult(value=None), expected_value=None) is None
        )

        with pytest.raises(AssertionError):
            assert_metric_result(MetricResult(value=0.0), expected_value=None)

    def test_omitting_the_expected_value_checks_nothing_about_it(self):
        assert assert_metric_result(MetricResult(value=7.0)) is None

    def test_an_unexpected_error_is_refused(self):
        with pytest.raises(AssertionError):
            assert_metric_result(MetricResult(value=None, error="boom"))

    def test_an_expected_error_is_required(self):
        assert (
            assert_metric_result(
                MetricResult(value=None, error="boom"), expect_error=True
            )
            is None
        )

        with pytest.raises(AssertionError):
            assert_metric_result(MetricResult(value=1.0), expect_error=True)

    def test_expected_details_must_be_non_empty(self):
        assert (
            assert_metric_result(
                MetricResult(value=1.0, details={"nulls": 5}), expect_details=True
            )
            is None
        )

        with pytest.raises(AssertionError):
            assert_metric_result(MetricResult(value=1.0), expect_details=True)


class TestComparingTwoFrames:
    LEFT = pl.DataFrame({"x": [1], "y": [2.0]})

    def test_identical_frames_are_equal(self):
        assert assert_dataframe_equals(self.LEFT, self.LEFT.clone()) is None

    def test_a_lazyframe_is_collected_first(self):
        assert assert_dataframe_equals(self.LEFT.lazy(), self.LEFT) is None

    def test_reordered_columns_are_refused_by_default(self):
        with pytest.raises(AssertionError) as raised:
            assert_dataframe_equals(self.LEFT, pl.DataFrame({"y": [2.0], "x": [1]}))

        assert "Column mismatch" in str(raised.value)

    def test_reordered_columns_are_accepted_when_the_flag_says_so(self):
        """The defect this file found: the flag governed the helper's own
        column comparison and was then overruled by Polars', which enforces
        order regardless. The caller could not switch off a check they had
        explicitly switched off."""
        assert (
            assert_dataframe_equals(
                self.LEFT,
                pl.DataFrame({"y": [2.0], "x": [1]}),
                check_column_order=False,
            )
            is None
        )

    def test_ignoring_column_order_does_not_ignore_the_values(self):
        """Non-vacuity for the fix. Forwarding the flag must relax ordering
        and nothing else -- otherwise the repair would have turned a check
        that was too strict into one that holds nothing."""
        with pytest.raises(AssertionError) as raised:
            assert_dataframe_equals(
                self.LEFT,
                pl.DataFrame({"y": [99.0], "x": [1]}),
                check_column_order=False,
            )

        assert "values differ" in str(raised.value)

    def test_a_differing_shape_is_refused(self):
        with pytest.raises(AssertionError) as raised:
            assert_dataframe_equals(
                self.LEFT, pl.DataFrame({"x": [1, 2], "y": [2.0, 3.0]})
            )

        assert "Shape mismatch" in str(raised.value)

    def test_a_differing_dtype_is_refused(self):
        with pytest.raises(AssertionError) as raised:
            assert_dataframe_equals(self.LEFT, pl.DataFrame({"x": [1.0], "y": [2.0]}))

        assert "Dtype mismatch" in str(raised.value)

    def test_a_differing_dtype_is_allowed_when_the_flag_says_so(self):
        assert (
            assert_dataframe_equals(
                self.LEFT, pl.DataFrame({"x": [1.0], "y": [2.0]}), check_dtype=False
            )
            is None
        )
