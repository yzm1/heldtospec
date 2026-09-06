"""Assertion utilities for testing HeldToSpec plugins."""

from typing import Any

from heldtospec.api import ValidationResult
from heldtospec.metric_result import MetricResult

_EXPECTED_VALUE_UNSET = object()


def _error_rows(result: "ValidationResult") -> list[dict[str, Any]]:
    """The error records in a result, which are not the same as its violations.

    `assert_no_errors` asserted `result.passed`, and `passed` is about
    *thresholds*. So a clean run whose data merely broke a gate was reported as
    having errors:

        threshold violation run: passed=False violations=1
          assert_no_errors -> AssertionError: Expected no errors but got
                              violations: [{'metric': 'column_null_percentage'...

    and a run that genuinely failed to evaluate came back with a message
    contradicting itself:

        setup-error run: passed=False violations=0 exit=4
          assert_no_errors -> AssertionError: Expected no errors but got
                              violations: []

    Errors live in the results frame, not the violation list, and
    `evaluator.is_error_record` is the one predicate that recognises them.
    """
    from heldtospec.evaluator import is_error_record

    frame = getattr(result, "results", None)
    if frame is None or getattr(frame, "height", 0) == 0:
        return []
    return [row for row in frame.to_dicts() if is_error_record(row)]


def assert_metric_result(
    result: MetricResult,
    expected_value: Any = _EXPECTED_VALUE_UNSET,
    expect_error: bool = False,
    expect_details: bool = False,
) -> None:
    """
    Assert properties of a MetricResult.

    Parameters
    ----------
    result : MetricResult
        The metric result to check.
    expected_value : Any, optional
        Expected metric value. If provided (including ``None``), asserts value
        matches.
    expect_error : bool, default=False
        Whether an error is expected. If True, asserts result.error is not None.
    expect_details : bool, default=False
        Whether details are expected. If True, asserts result.details is not empty.

    Raises
    ------
    AssertionError
        If any assertion fails.

    Examples
    --------
    >>> from heldtospec.metric_result import MetricResult
    >>> result = MetricResult(value=100.0, details={"null_count": 5})
    >>> assert_metric_result(result, expected_value=100.0)
    >>> assert_metric_result(result, expect_error=False, expect_details=True)
    """
    assert isinstance(result, MetricResult), (
        f"Expected MetricResult, got {type(result)}"
    )

    if expected_value is not _EXPECTED_VALUE_UNSET:
        assert result.value == expected_value, (
            f"Expected value {expected_value}, got {result.value}"
        )

    if expect_error:
        assert result.error is not None, "Expected error but got None"
    else:
        assert result.error is None, f"Expected no error but got: {result.error}"

    if expect_details:
        assert result.details, "Expected details but got empty dict"


def assert_validation_passed(result: ValidationResult) -> None:
    """
    Assert that a validation passed.

    Parameters
    ----------
    result : ValidationResult
        The validation result to check.

    Raises
    ------
    AssertionError
        If validation did not pass.

    Examples
    --------
    >>> import polars as pl
    >>> from heldtospec.api import ValidationResult
    >>> result = ValidationResult(results=pl.DataFrame({"metric": ["row_count"]}))
    >>> assert_validation_passed(result)
    """
    assert isinstance(result, ValidationResult), (
        f"Expected ValidationResult, got {type(result)}"
    )
    assert result.passed, (
        f"Expected validation to pass but got violations: {result.violations}"
    )


def assert_validation_failed(
    result: ValidationResult,
    expected_violation_count: int | None = None,
) -> None:
    """
    Assert that a validation failed.

    Parameters
    ----------
    result : ValidationResult
        The validation result to check.
    expected_violation_count : int | None
        Expected number of violations. If provided, asserts count matches.

    Raises
    ------
    AssertionError
        If validation passed or violation count doesn't match.

    Examples
    --------
    >>> import polars as pl
    >>> from heldtospec.api import ValidationResult
    >>> from heldtospec.errors import ExitCode

    `passed` is a derived, read-only property, so a failing result is built by
    giving it a failing exit code. There is no `passed=` argument to pass.

    >>> result = ValidationResult(
    ...     results=pl.DataFrame({"metric": ["row_count"]}),
    ...     violations=[{"metric": "row_count"}, {"metric": "null_pct"}],
    ...     exit_code=ExitCode.THRESHOLD_VIOLATION,
    ... )
    >>> assert_validation_failed(result, expected_violation_count=2)
    """
    assert isinstance(result, ValidationResult), (
        f"Expected ValidationResult, got {type(result)}"
    )
    assert not result.passed, "Expected validation to fail but it passed"
    # A run can fail with zero violations - a metric that raised, or a scope with
    # no evaluation handler, fails the run through the error channel instead.
    # Requiring violations unconditionally made it impossible to assert that
    # kind of failure: `assert_validation_failed` on an exit-4 run raised
    # "Expected violations but got none".
    assert result.violations or _error_rows(result), (
        "Expected the validation to fail with a violation or an error, but it "
        "reported neither"
    )

    if expected_violation_count is not None:
        actual_count = len(result.violations)
        assert actual_count == expected_violation_count, (
            f"Expected {expected_violation_count} violations, got {actual_count}"
        )


def assert_no_errors(result: ValidationResult | MetricResult) -> None:
    """
    Assert that a result contains no errors.

    Parameters
    ----------
    result : ValidationResult | MetricResult
        The result to check.

    Raises
    ------
    AssertionError
        If result contains errors.

    Examples
    --------
    >>> from heldtospec.metric_result import MetricResult
    >>> result = MetricResult(value=100.0)
    >>> assert_no_errors(result)
    """
    if isinstance(result, MetricResult):
        assert result.error is None, f"Expected no error but got: {result.error}"
    elif isinstance(result, ValidationResult):
        errors = _error_rows(result)
        assert not errors, f"Expected no errors but got: {errors}"
    else:
        raise TypeError(f"Unsupported result type: {type(result)}")


def assert_dataframe_equals(
    actual: Any,
    expected: Any,
    check_column_order: bool = True,
    check_dtype: bool = True,
) -> None:
    """
    Assert that two DataFrames are equal.

    Parameters
    ----------
    actual : pl.DataFrame | pl.LazyFrame
        Actual DataFrame/LazyFrame.
    expected : pl.DataFrame | pl.LazyFrame
        Expected DataFrame/LazyFrame.
    check_column_order : bool, default=True
        Whether to check column order.
    check_dtype : bool, default=True
        Whether to check data types.

    Raises
    ------
    AssertionError
        If DataFrames are not equal.
    """
    from polars.testing import assert_frame_equal

    # Collect if LazyFrame
    if hasattr(actual, "collect"):
        actual = actual.collect()
    if hasattr(expected, "collect"):
        expected = expected.collect()

    # Check shape
    assert actual.shape == expected.shape, (
        f"Shape mismatch: {actual.shape} vs {expected.shape}"
    )

    # Check columns
    if check_column_order:
        assert actual.columns == expected.columns, (
            f"Column mismatch: {actual.columns} vs {expected.columns}"
        )
    else:
        assert set(actual.columns) == set(expected.columns), (
            f"Column set mismatch: {set(actual.columns)} vs {set(expected.columns)}"
        )

    # Check dtypes
    if check_dtype:
        for col in actual.columns:
            assert actual[col].dtype == expected[col].dtype, (
                f"Dtype mismatch for column '{col}': {actual[col].dtype} vs {expected[col].dtype}"
            )

    # Check values.
    #
    # `check_column_order` has to be forwarded, not merely used above. Polars
    # enforces column order by default, so a caller who passed
    # `check_column_order=False` -- having reordered a `select()` -- got the
    # set comparison they asked for and then this, which they cannot switch
    # off and which contradicts the argument they passed:
    #
    #     assert_dataframe_equals(a, b, check_column_order=False)
    #     AssertionError: DataFrame values differ: DataFrames are different
    #                     (columns are not in the same order)
    try:
        assert_frame_equal(
            actual,
            expected,
            check_dtypes=check_dtype,
            check_column_order=check_column_order,
        )
    except AssertionError as e:
        raise AssertionError(f"DataFrame values differ: {e}") from e
