"""
Property-based tests for metrics using Hypothesis.
"""

import math
import statistics
import sys

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from heldtospec.metrics.basic_stats import (
    ColumnMax,
    ColumnMean,
    ColumnMin,
    ColumnNullPercentage,
)
from heldtospec.metrics.validity_checks import enum_check, range_check, regex_match

# Strategy for generating lists of optional floats (including None, NaN, Inf)
# Restrict magnitude to avoid overflow issues during summation in tests
floats_with_none = st.lists(
    st.one_of(
        st.none(),
        st.floats(min_value=-1e100, max_value=1e100),
        st.just(float("nan")),
        st.just(float("inf")),
        st.just(float("-inf")),
    ),
    min_size=0,
    max_size=100,
)

# Strategy for generating lists of optional integers
# Restrict to 64-bit signed integer range for Polars compatibility
ints_with_none = st.lists(
    st.one_of(st.none(), st.integers(min_value=-(2**63), max_value=2**63 - 1)),
    min_size=0,
    max_size=100,
)


class TestColumnNullPercentageProperties:
    """Property-based tests for ColumnNullPercentage."""

    @given(data=ints_with_none)
    @settings(
        suppress_health_check=[
            HealthCheck.function_scoped_fixture,
            HealthCheck.too_slow,
        ]
    )
    def test_null_percentage_always_0_to_100(self, data: list[int | None]):
        """Test that null percentage is always between 0 and 100."""
        df = pl.DataFrame({"col": data}).lazy()
        metric = ColumnNullPercentage()
        result = metric(df)

        assert result.value is not None
        assert 0.0 <= result.value <= 100.0

    @given(data=ints_with_none)
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_null_percentage_matches_manual_calculation(self, data: list[int | None]):
        """Test that null percentage matches manual calculation."""
        df = pl.DataFrame({"col": data}).lazy()
        metric = ColumnNullPercentage()
        result = metric(df)

        if not data:
            expected = 0.0
        else:
            null_count = data.count(None)
            total_count = len(data)
            expected = (null_count / total_count) * 100.0

        assert math.isclose(result.value, expected, rel_tol=1e-9)

    def test_null_percentage_empty_dataframe(self):
        """Test null percentage on empty DataFrame."""
        df = pl.DataFrame({"col": []}, schema={"col": pl.Int64}).lazy()
        metric = ColumnNullPercentage()
        result = metric(df)
        assert result.value == 0.0


def summation_tolerance(values: list[float]) -> float:
    """The largest disagreement two correct float64 means may legitimately show.

    Adding floats is not associative, so a mean computed in a different order
    is a different number -- and `rel_tol` against the *result* asks for
    accuracy the arithmetic does not have. Hypothesis found
    `[999999998935517.0, 0.0625, -999999998916096.0]`, where two huge opposite
    terms cancel to 19421.0625: the sum of magnitudes is 2e15 against a total
    of 1.9e4, a condition number of 1.0e11. At that conditioning float64
    guarantees roughly *no* correct significant digits, and the old
    `rel_tol=1e-6` was unmeetable. Polars was not wrong; the assertion was.

    The standard bound for summing n floats is `n * eps * sum(|x|)`, so for
    the mean it is `eps * sum(|x|)`. The factor of 8 is slack for Polars'
    chunked summation and the final division. Where the data is
    well-conditioned this stays near `1e-15` relative, so the test keeps its
    teeth; it only widens exactly as far as cancellation demands.
    """
    scale = math.fsum(abs(value) for value in values)
    return max(8 * sys.float_info.epsilon * scale, 1e-12)


class TestColumnMeanProperties:
    """Property-based tests for ColumnMean."""

    @given(data=floats_with_none)
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_mean_matches_statistics_mean(self, data: list[float | None]):
        """Test that ColumnMean matches statistics.mean (ignoring Nones)."""
        # Filter out None for manual calculation
        valid_data = [x for x in data if x is not None]

        df = pl.DataFrame({"col": data}, schema={"col": pl.Float64}).lazy()
        metric = ColumnMean()
        result = metric(df)

        if not valid_data:
            assert result.value is None
        else:
            try:
                expected = statistics.mean(valid_data)
            except OverflowError:
                return

            if math.isnan(expected):
                assert math.isnan(result.value)
            elif math.isinf(expected):
                assert math.isinf(result.value)
                assert (expected > 0) == (result.value > 0)
            else:
                assert result.value is not None
                assert abs(result.value - expected) <= summation_tolerance(
                    valid_data
                ), (
                    f"mean {result.value!r} differs from {expected!r} by more "
                    f"than float64 summation can explain for {valid_data!r}"
                )

    @given(
        data=st.lists(
            st.floats(
                allow_nan=False, allow_infinity=False, min_value=-1e15, max_value=1e15
            ),
            min_size=1,
        )
    )
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_mean_finite_numbers(self, data: list[float]):
        """Test mean with only finite numbers (no None, NaN, Inf)."""
        df = pl.DataFrame({"col": data}).lazy()
        metric = ColumnMean()
        result = metric(df)

        # `math.fsum` is exactly rounded, so this is the true mean rather than
        # one particular summation order's answer. `sum()` was the reference
        # before, which made the test a comparison of two equally arbitrary
        # orderings.
        expected = math.fsum(data) / len(data)
        assert abs(result.value - expected) <= summation_tolerance(data), (
            f"mean {result.value!r} differs from the exact {expected!r} by "
            f"more than float64 summation can explain for {data!r}"
        )

    def test_mean_empty_dataframe(self):
        """Test mean on empty DataFrame."""
        df = pl.DataFrame({"col": []}, schema={"col": pl.Float64}).lazy()
        metric = ColumnMean()
        result = metric(df)
        assert result.value is None

    def test_mean_all_none(self):
        """Test mean on DataFrame with all None."""
        df = pl.DataFrame({"col": [None, None]}, schema={"col": pl.Float64}).lazy()
        metric = ColumnMean()
        result = metric(df)
        assert result.value is None


class TestEdgeCases:
    """Property-based tests for edge cases (1-row, all nulls, constant values)."""

    @given(
        data=st.lists(
            st.floats(allow_nan=False, allow_infinity=False), min_size=1, max_size=1
        )
    )
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_single_value_min_max(self, data: list[float]):
        """Test that min and max are equal to the single value."""
        df = pl.DataFrame({"col": data}).lazy()

        min_metric = ColumnMin()
        max_metric = ColumnMax()

        min_res = min_metric(df)
        max_res = max_metric(df)

        assert min_res.value == data[0]
        assert max_res.value == data[0]

    @given(data=st.lists(st.none(), min_size=1, max_size=10))
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_all_nulls_min_max(self, data: list[None]):
        """Test that min and max are None for all-null data."""
        df = pl.DataFrame({"col": data}, schema={"col": pl.Float64}).lazy()

        min_metric = ColumnMin()
        max_metric = ColumnMax()

        assert min_metric(df).value is None
        assert max_metric(df).value is None

    @given(
        val=st.floats(allow_nan=False, allow_infinity=False),
        size=st.integers(min_value=2, max_value=10),
    )
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_constant_value_min_max(self, val: float, size: int):
        """Test that min and max are equal to the constant value."""
        data = [val] * size
        df = pl.DataFrame({"col": data}).lazy()

        min_metric = ColumnMin()
        max_metric = ColumnMax()

        assert math.isclose(min_metric(df).value, val, rel_tol=1e-9)
        assert math.isclose(max_metric(df).value, val, rel_tol=1e-9)


class TestParameterizedMetrics:
    """Property-based tests for parameterized metrics invalid handling."""

    @given(pattern=st.text())
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_regex_match_invalid_pattern(self, pattern: str):
        """Test that regex_match handles invalid patterns gracefully (raises ValueError)."""
        # We only care about invalid patterns. Valid ones are fine.
        #
        # Warnings are suppressed while *classifying* the pattern. This step
        # only asks "is this compilable?", and the suite runs with warnings as
        # errors: `re.compile("[[")` emits a FutureWarning ("Possible nested
        # set") *before* raising PatternError, so the warning-as-error escaped
        # `except re.error` and failed the test in its own setup, having never
        # called the metric. Hypothesis found `[[` and stored it, so it replayed
        # every run thereafter.
        #
        # `regex_match` itself was correct throughout - it catches `re.error`
        # and raises `ValueError: Invalid regex pattern '[[': unterminated
        # character set`, which is exactly what this test asserts below. The
        # suppression is scoped to the probe so the assertion still runs with
        # warnings as errors.
        import re
        import warnings

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                re.compile(pattern)
            # If it compiles, it's valid, so we skip this test case
            return
        except re.error:
            pass

        df = pl.DataFrame({"col": ["a", "b"]}).lazy()

        # It should raise ValueError, not crash with internal error
        with pytest.raises(ValueError, match="Invalid regex pattern"):
            regex_match(df, pattern=pattern)

    @given(min_val=st.floats(allow_nan=False), max_val=st.floats(allow_nan=False))
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_range_check_invalid_range(self, min_val: float, max_val: float):
        """Test range_check with min > max."""
        if min_val <= max_val:
            return

        df = pl.DataFrame({"col": [1.0, 2.0]}).lazy()

        # Implementation raises ValueError if min > max
        with pytest.raises(ValueError, match="Invalid range"):
            range_check(df, min=min_val, max=max_val)

    @given(allowed=st.lists(st.text(), min_size=0, max_size=0))
    @settings(suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_enum_check_empty_allowed(self, allowed: list[str]):
        """Test enum_check with empty allowed list."""
        df = pl.DataFrame({"col": ["a", "b"]}).lazy()

        # If allowed is empty, nothing matches. Result should be 0.0.
        result = enum_check(df, allowed=allowed)
        assert result.value == 0.0


class TestRegexPatternsThatWarnBeforeFailing:
    """`[[` is invalid *and* warns, which is what made the property test above
    fail in its own setup rather than in an assertion.

    Python emits `FutureWarning: Possible nested set at position 1` and then
    raises `PatternError: unterminated character set`. `regex_match` was correct
    throughout - it catches `re.error` and reports a clear `ValueError` - but
    nothing pinned that specific pattern, so the only thing that noticed it was
    a randomly generated Hypothesis example.

    A generated example that found a real fragility is worth keeping as a named
    case: the property test may not draw it again, and the stored example
    database is not committed.
    """

    def test_a_warning_emitting_invalid_pattern_is_reported_clearly(self):
        frame = pl.DataFrame({"col": ["a", "[", "b"]}).lazy()
        with pytest.raises(ValueError, match="Invalid regex pattern"):
            regex_match(frame, pattern="[[")

    def test_the_message_names_the_pattern_and_the_reason(self):
        """A rejection that does not say which pattern or why leaves the user
        searching their config."""
        frame = pl.DataFrame({"col": ["a"]}).lazy()
        with pytest.raises(ValueError) as caught:
            regex_match(frame, pattern="[[")
        message = str(caught.value)
        assert "[[" in message
        assert "character set" in message

    def test_an_ordinary_pattern_still_matches(self):
        """Over-correction guard: valid patterns must keep working."""
        frame = pl.DataFrame({"col": ["a", "b", "1"]}).lazy()
        assert regex_match(frame, pattern="[a-z]").value == pytest.approx(
            66.67, abs=0.01
        )
