"""Tests for the example plugin metrics."""

import polars as pl
import pytest

# Import the metrics module which registers metrics on import
import quivra_example_plugin.metrics  # noqa: F401

from quivra.registry import metric


class TestMeanDeviation:
    """Tests for the mean_deviation metric."""

    def test_exact_match(self) -> None:
        """When mean equals expected, deviation should be 0."""
        metric_fn = metric("mean_deviation")
        df = pl.DataFrame({"value": [8.0, 10.0, 12.0]}).lazy()  # mean = 10

        result = metric_fn(df, expected=10.0)

        assert result.value == 0.0
        assert result.details["actual_mean"] == 10.0

    def test_positive_deviation(self) -> None:
        """Deviation should be absolute difference from expected."""
        metric_fn = metric("mean_deviation")
        df = pl.DataFrame({"value": [90.0, 90.0, 90.0]}).lazy()  # mean = 90

        result = metric_fn(df, expected=100.0)

        assert result.value == 10.0
        assert result.details["actual_mean"] == 90.0
        assert result.details["deviation"] == 10.0

    def test_empty_dataframe(self) -> None:
        """Empty DataFrame should return None."""
        metric_fn = metric("mean_deviation")
        df = pl.DataFrame({"value": []}).lazy()

        result = metric_fn(df, expected=100.0)

        assert result.value is None


class TestWithinTolerance:
    """Tests for the within_tolerance metric."""

    def test_all_within_tolerance(self) -> None:
        """All values within tolerance should return 100%."""
        metric_fn = metric("within_tolerance")
        # Values between 90 and 110 are within 10% of 100
        df = pl.DataFrame({"value": [95.0, 100.0, 105.0]}).lazy()

        result = metric_fn(df, expected=100.0, tolerance_pct=10.0)

        assert result.value == 100.0

    def test_none_within_tolerance(self) -> None:
        """No values within tolerance should return 0%."""
        metric_fn = metric("within_tolerance")
        # Values outside 95-105 range
        df = pl.DataFrame({"value": [50.0, 150.0, 200.0]}).lazy()

        result = metric_fn(df, expected=100.0, tolerance_pct=5.0)

        assert result.value == 0.0

    def test_partial_within_tolerance(self) -> None:
        """Some values within tolerance should return correct percentage."""
        metric_fn = metric("within_tolerance")
        # 2 out of 4 values within 90-110 range
        df = pl.DataFrame({"value": [95.0, 105.0, 50.0, 150.0]}).lazy()

        result = metric_fn(df, expected=100.0, tolerance_pct=10.0)

        assert result.value == 50.0

    def test_default_tolerance(self) -> None:
        """Default tolerance of 10% should be used."""
        metric_fn = metric("within_tolerance")
        # All values within 10% of 100 (90-110)
        df = pl.DataFrame({"value": [95.0, 100.0, 105.0]}).lazy()

        # Call without explicit tolerance_pct - should use default 10%
        result = metric_fn(df, expected=100.0)

        assert result.value == 100.0


class TestCountAboveThreshold:
    """Tests for the count_above_threshold metric."""

    def test_all_above(self) -> None:
        """All values above threshold."""
        metric_fn = metric("example.count_above_threshold")
        df = pl.DataFrame({"value": [10.0, 20.0, 30.0]}).lazy()

        result = metric_fn(df, threshold=5.0)

        assert result.value == 3

    def test_none_above(self) -> None:
        """No values above threshold."""
        metric_fn = metric("example.count_above_threshold")
        df = pl.DataFrame({"value": [1.0, 2.0, 3.0]}).lazy()

        result = metric_fn(df, threshold=100.0)

        assert result.value == 0

    def test_default_threshold(self) -> None:
        """Default threshold of 0.0 should be used."""
        metric_fn = metric("example.count_above_threshold")
        df = pl.DataFrame({"value": [-1.0, 0.0, 1.0, 2.0]}).lazy()

        # Default threshold is 0.0, so only positive values count
        result = metric_fn(df)

        assert result.value == 2  # 1.0 and 2.0 are > 0
