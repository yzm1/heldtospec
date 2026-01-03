"""
Property-based tests for metrics using Hypothesis.
"""

import math
import statistics
from typing import List, Optional, Union

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from src.metrics.basic_stats import ColumnMean, ColumnNullPercentage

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
                assert math.isclose(result.value, expected, rel_tol=1e-6)

    @given(
        data=st.lists(
            st.floats(
                allow_nan=False, allow_infinity=False, min_value=-1e100, max_value=1e100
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

        expected = sum(data) / len(data)
        assert math.isclose(result.value, expected, rel_tol=1e-6)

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
