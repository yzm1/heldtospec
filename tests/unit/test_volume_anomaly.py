"""Tests for volume_anomaly metric."""

import polars as pl
import pytest

from quivra.metrics.stability_checks import volume_anomaly


class TestVolumeAnomaly:
    """Test volume_anomaly metric."""

    def test_no_anomaly_within_tolerance(self):
        """Test normal case: row count within expected tolerance."""
        df = pl.LazyFrame({"id": range(1, 101)})  # 100 rows

        result = volume_anomaly(df, expected_count=100, tolerance_percentage=10.0)

        assert result.value is False
        assert result.details["actual_count"] == 100
        assert result.details["expected_count"] == 100
        assert result.details["deviation_percentage"] == 0.0
        assert result.details["is_outside_tolerance"] is False

    def test_anomaly_below_tolerance(self):
        """Test anomaly: row count below expected tolerance."""
        df = pl.LazyFrame({"id": range(1, 81)})  # 80 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=10.0,  # Allows 90-110
        )

        assert result.value is True
        assert result.details["actual_count"] == 80
        assert result.details["min_acceptable"] == 90
        assert result.details["max_acceptable"] == 110
        assert result.details["deviation_percentage"] == -20.0
        assert result.details["is_outside_tolerance"] is True
        assert "anomaly_reasons" in result.details

    def test_anomaly_above_tolerance(self):
        """Test anomaly: row count above expected tolerance."""
        df = pl.LazyFrame({"id": range(1, 121)})  # 120 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=10.0,  # Allows 90-110
        )

        assert result.value is True
        assert result.details["actual_count"] == 120
        assert result.details["deviation_percentage"] == 20.0
        assert result.details["is_outside_tolerance"] is True

    def test_edge_of_tolerance_acceptable(self):
        """Test edge case: exactly at tolerance boundary should be acceptable."""
        df = pl.LazyFrame({"id": range(1, 91)})  # 90 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=10.0,  # Allows 90-110
        )

        # 90 is the minimum acceptable, so no anomaly
        assert result.value is False
        assert result.details["actual_count"] == 90
        assert result.details["min_acceptable"] == 90
        assert result.details["is_outside_tolerance"] is False

    def test_hard_minimum_only(self):
        """Test with only hard minimum bound."""
        df = pl.LazyFrame({"id": range(1, 51)})  # 50 rows

        result = volume_anomaly(df, min_count=100)

        assert result.value is True
        assert result.details["actual_count"] == 50
        assert result.details["min_acceptable"] == 100
        assert result.details["is_below_min"] is True

    def test_hard_maximum_only(self):
        """Test with only hard maximum bound."""
        df = pl.LazyFrame({"id": range(1, 201)})  # 200 rows

        result = volume_anomaly(df, max_count=150)

        assert result.value is True
        assert result.details["actual_count"] == 200
        assert result.details["max_acceptable"] == 150
        assert result.details["is_above_max"] is True

    def test_within_min_max_bounds(self):
        """Test normal case with min/max bounds."""
        df = pl.LazyFrame({"id": range(1, 101)})  # 100 rows

        result = volume_anomaly(df, min_count=50, max_count=150)

        assert result.value is False
        assert result.details["actual_count"] == 100
        assert result.details["min_acceptable"] == 50
        assert result.details["max_acceptable"] == 150

    def test_combined_expected_and_hard_bounds(self):
        """Test with both expected count and hard bounds."""
        df = pl.LazyFrame({"id": range(1, 61)})  # 60 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=20.0,  # Would allow 80-120
            min_count=70,  # But hard minimum is 70
        )

        # 60 is below hard minimum of 70, so anomaly
        assert result.value is True
        assert result.details["actual_count"] == 60
        assert result.details["is_below_min"] is True
        # Min acceptable should be the stricter of the two (70)
        assert result.details["min_acceptable"] == 80  # max(80, 70)

    def test_hard_minimum_overrides_tolerance(self):
        """Test that hard minimum overrides tolerance when stricter."""
        df = pl.LazyFrame({"id": range(1, 86)})  # 85 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=20.0,  # Would allow 80-120
            min_count=90,  # Stricter than tolerance minimum of 80
        )

        # 85 is within expected tolerance (80-120) but below hard minimum (90)
        assert result.value is True
        assert result.details["is_below_min"] is True
        # min_acceptable should be stricter bound (90)
        assert result.details["min_acceptable"] == 90

    def test_empty_dataframe(self):
        """Test with empty DataFrame."""
        df = pl.LazyFrame({"id": []}, schema={"id": pl.Int64})

        result = volume_anomaly(df, expected_count=100)

        assert result.value is True
        assert result.details["actual_count"] == 0
        assert result.details["is_outside_tolerance"] is True

    def test_zero_expected_count(self):
        """Test with expected count of zero."""
        df = pl.LazyFrame({"id": []}, schema={"id": pl.Int64})

        result = volume_anomaly(df, expected_count=0, tolerance_percentage=0.0)

        assert result.value is False
        assert result.details["actual_count"] == 0
        assert result.details["deviation_percentage"] is not None  # Would be 0/0 = nan

    def test_strict_tolerance(self):
        """Test with very strict tolerance."""
        df = pl.LazyFrame({"id": range(1, 103)})  # 102 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=1.0,  # Only allows 99-101
        )

        assert result.value is True
        assert result.details["actual_count"] == 102
        assert result.details["min_acceptable"] == 99
        assert result.details["max_acceptable"] == 101

    def test_no_parameters_provided(self):
        """Test when no validation parameters are provided."""
        df = pl.LazyFrame({"id": range(1, 101)})

        result = volume_anomaly(df)

        # Without any constraints, should not flag anomaly
        assert result.value is False
        assert result.details["actual_count"] == 100
        assert result.details["expected_count"] is None
        assert result.details["min_acceptable"] is None
        assert result.details["max_acceptable"] is None

    def test_large_dataframe(self):
        """Test with larger DataFrame."""
        df = pl.LazyFrame({"id": range(1, 1_000_001)})  # 1 million rows

        result = volume_anomaly(
            df,
            expected_count=1_000_000,
            tolerance_percentage=0.1,  # Very tight: 999,000 - 1,001,000
        )

        assert result.value is False
        assert result.details["actual_count"] == 1_000_000
        assert result.details["is_outside_tolerance"] is False

    def test_anomaly_reasons_multiple(self):
        """Test anomaly reasons when multiple conditions violated."""
        df = pl.LazyFrame({"id": range(1, 31)})  # 30 rows

        result = volume_anomaly(
            df,
            expected_count=100,
            tolerance_percentage=10.0,  # Allows 90-110
            min_count=50,
        )

        # Violates both: below expected tolerance AND below hard minimum
        assert result.value is True
        assert "anomaly_reasons" in result.details
        assert len(result.details["anomaly_reasons"]) >= 1
