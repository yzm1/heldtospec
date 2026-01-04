"""Unit tests for pearson_r metric."""

from __future__ import annotations

import os
import sys

import polars as pl
import pytest

# Add src to path to allow imports
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

from quivra_ml.pearson_r import PearsonR


class TestPearsonR:
    """Test PearsonR metric class."""

    def test_pearson_r_perfect_positive_correlation(self):
        """Test perfect positive linear correlation (r=1)."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0, 4.0, 5.0]})
        y = pl.Series("target", [2.0, 4.0, 6.0, 8.0, 10.0])

        result = metric(X, y)

        assert result.value is None
        assert "predictor" in result.details
        assert result.details["predictor"] == pytest.approx(1.0, abs=1e-6)

    def test_pearson_r_perfect_negative_correlation(self):
        """Test perfect negative linear correlation (r=-1)."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0, 4.0, 5.0]})
        y = pl.Series("target", [10.0, 8.0, 6.0, 4.0, 2.0])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] == pytest.approx(-1.0, abs=1e-6)

    def test_pearson_r_no_correlation(self):
        """Test zero correlation."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0, 4.0, 5.0]})
        y = pl.Series("target", [3.0, 3.0, 3.0, 3.0, 3.0])  # Constant y

        result = metric(X, y)

        # Constant y means correlation is undefined (< 2 unique values)
        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_multiple_predictors(self):
        """Test with multiple predictor columns."""
        metric = PearsonR()
        X = pl.LazyFrame(
            {
                "x1": [1.0, 2.0, 3.0, 4.0, 5.0],
                "x2": [5.0, 4.0, 3.0, 2.0, 1.0],
                "x3": [2.0, 2.0, 2.0, 2.0, 2.0],  # Constant
            }
        )
        y = pl.Series("target", [1.0, 2.0, 3.0, 4.0, 5.0])

        result = metric(X, y)

        assert len(result.details) == 3
        assert result.details["x1"] == pytest.approx(1.0, abs=1e-6)
        assert result.details["x2"] == pytest.approx(-1.0, abs=1e-6)
        assert result.details["x3"] is None  # Constant predictor

    def test_pearson_r_empty_dataframe(self):
        """Test with empty DataFrame."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": []}, schema={"predictor": pl.Float64})
        y = pl.Series("target", [], dtype=pl.Float64)

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_empty_y_series(self):
        """Test with non-empty X but empty y."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        y = pl.Series("target", [], dtype=pl.Float64)

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_with_nulls(self):
        """Test that nulls are dropped before correlation."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, None, 4.0, 5.0]})
        y = pl.Series("target", [2.0, 4.0, 6.0, None, 10.0])

        result = metric(X, y)

        # After dropping nulls, we have pairs: (1,2), (2,4), (5,10)
        # This should show positive correlation
        assert "predictor" in result.details
        assert result.details["predictor"] is not None
        assert result.details["predictor"] > 0

    def test_pearson_r_insufficient_data_after_dropna(self):
        """Test when < 2 pairs remain after dropping nulls."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, None, None]})
        y = pl.Series("target", [None, 2.0, None])

        result = metric(X, y)

        # No valid pairs or only 1 pair
        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_constant_predictor(self):
        """Test when predictor has < 2 unique values."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [5.0, 5.0, 5.0, 5.0]})
        y = pl.Series("target", [1.0, 2.0, 3.0, 4.0])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_constant_target(self):
        """Test when target has < 2 unique values."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0, 4.0]})
        y = pl.Series("target", [7.0, 7.0, 7.0, 7.0])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_collect_failure(self):
        """Test when LazyFrame collection fails."""
        metric = PearsonR()

        # Create a LazyFrame that will fail on collect
        # Use a filter that references a non-existent column
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        X = X.filter(pl.col("nonexistent") > 0)
        y = pl.Series("target", [1.0, 2.0, 3.0])

        result = metric(X, y)

        assert result.value is None
        assert result.details == {}
        # Log message is verified manually through stderr output

    def test_pearson_r_correlation_exception(self, monkeypatch):
        """Test when pl.corr() raises an exception."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        y = pl.Series("target", [1.0, 2.0, 3.0])

        # Mock pl.DataFrame.select to raise an exception
        original_select = pl.DataFrame.select

        def mock_select(self, *args, **kwargs):
            # Only raise on corr expressions
            if args and "corr" in str(args):
                raise RuntimeError("Correlation computation failed")
            return original_select(self, *args, **kwargs)

        monkeypatch.setattr(pl.DataFrame, "select", mock_select)

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None
        # Log message is verified manually through stderr output

    def test_pearson_r_with_nan_values(self):
        """Test handling of NaN values in data."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, float("nan"), 4.0, 5.0]})
        y = pl.Series("target", [2.0, 4.0, 6.0, 8.0, 10.0])

        result = metric(X, y)

        # NaN should be treated as null and dropped
        assert "predictor" in result.details
        assert result.details["predictor"] is not None

    def test_pearson_r_with_integer_data(self):
        """Test that integer data is properly cast to Float64."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1, 2, 3, 4, 5]})
        y = pl.Series("target", [2, 4, 6, 8, 10])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] == pytest.approx(1.0, abs=1e-6)

    def test_pearson_r_realistic_weak_correlation(self):
        """Test with realistic data showing weak correlation."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.5, 2.3, 3.1, 2.8, 4.2, 3.9, 5.1, 4.7]})
        y = pl.Series("target", [10.2, 12.1, 11.8, 13.5, 14.1, 13.9, 15.3, 14.8])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is not None
        # Should show positive correlation
        assert 0 < result.details["predictor"] < 1

    def test_pearson_r_two_point_minimum(self):
        """Test with exactly 2 data points (minimum for correlation)."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0]})
        y = pl.Series("target", [3.0, 6.0])

        result = metric(X, y)

        assert "predictor" in result.details
        # With 2 points, correlation is always ±1 or None
        assert result.details["predictor"] is not None

    def test_pearson_r_mixed_data_types(self):
        """Test with mixed numeric types (int, float)."""
        metric = PearsonR()
        X = pl.LazyFrame(
            {
                "int_col": [1, 2, 3, 4, 5],
                "float_col": [1.0, 2.5, 3.2, 4.1, 5.3],
            }
        )
        y = pl.Series("target", [10, 20, 30, 40, 50])

        result = metric(X, y)

        assert len(result.details) == 2
        assert result.details["int_col"] is not None
        assert result.details["float_col"] is not None
        assert result.details["int_col"] == pytest.approx(1.0, abs=1e-6)
        assert result.details["float_col"] > 0.9  # Should be highly correlated

    def test_pearson_r_name_attribute(self):
        """Test that the metric has the correct name attribute."""
        metric = PearsonR()
        assert metric.name == "pearson_r"

    def test_pearson_r_correlation_returns_none_value(self, monkeypatch):
        """Test when pl.corr returns None (edge case)."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        y = pl.Series("target", [1.0, 2.0, 3.0])

        # Mock the item() method to return None
        original_select = pl.DataFrame.select

        def mock_select(self, *args, **kwargs):
            result_df = original_select(self, *args, **kwargs)
            # Create a mock that returns None for item()
            if args and "corr" in str(args):

                class MockResult:
                    def item(self):
                        return None

                return MockResult()
            return result_df

        monkeypatch.setattr(pl.DataFrame, "select", mock_select)

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None
        assert result["predictor"] > 0

    def test_pearson_r_insufficient_data_after_dropna(self):
        """Test when < 2 pairs remain after dropping nulls."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, None, None]})
        y = pl.Series("target", [None, 2.0, None])

        result = metric(X, y)

        # No valid pairs or only 1 pair
        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_constant_predictor(self):
        """Test when predictor has < 2 unique values."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [5.0, 5.0, 5.0, 5.0]})
        y = pl.Series("target", [1.0, 2.0, 3.0, 4.0])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_constant_target(self):
        """Test when target has < 2 unique values."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0, 4.0]})
        y = pl.Series("target", [7.0, 7.0, 7.0, 7.0])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None

    def test_pearson_r_collect_failure(self):
        """Test when LazyFrame collection fails."""
        metric = PearsonR()

        # Create a LazyFrame that will fail on collect
        # Use a filter that references a non-existent column
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        X = X.filter(pl.col("nonexistent") > 0)
        y = pl.Series("target", [1.0, 2.0, 3.0])

        result = metric(X, y)

        assert result.details == {}
        # Log message is verified manually through stderr output

    def test_pearson_r_correlation_exception(self, monkeypatch):
        """Test when pl.corr() raises an exception."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        y = pl.Series("target", [1.0, 2.0, 3.0])

        # Mock pl.DataFrame.select to raise an exception
        original_select = pl.DataFrame.select

        def mock_select(self, *args, **kwargs):
            # Only raise on corr expressions
            if args and "corr" in str(args):
                raise RuntimeError("Correlation computation failed")
            return original_select(self, *args, **kwargs)

        monkeypatch.setattr(pl.DataFrame, "select", mock_select)

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None
        # Log message is verified manually through stderr output

    def test_pearson_r_with_nan_values(self):
        """Test handling of NaN values in data."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, float("nan"), 4.0, 5.0]})
        y = pl.Series("target", [2.0, 4.0, 6.0, 8.0, 10.0])

        result = metric(X, y)

        # NaN should be treated as null and dropped
        assert "predictor" in result.details
        assert result.details["predictor"] is not None

    def test_pearson_r_with_integer_data(self):
        """Test that integer data is properly cast to Float64."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1, 2, 3, 4, 5]})
        y = pl.Series("target", [2, 4, 6, 8, 10])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] == pytest.approx(1.0, abs=1e-6)

    def test_pearson_r_realistic_weak_correlation(self):
        """Test with realistic data showing weak correlation."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.5, 2.3, 3.1, 2.8, 4.2, 3.9, 5.1, 4.7]})
        y = pl.Series("target", [10.2, 12.1, 11.8, 13.5, 14.1, 13.9, 15.3, 14.8])

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is not None
        # Should show positive correlation
        assert 0 < result.details["predictor"] < 1

    def test_pearson_r_two_point_minimum(self):
        """Test with exactly 2 data points (minimum for correlation)."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0]})
        y = pl.Series("target", [3.0, 6.0])

        result = metric(X, y)

        assert "predictor" in result.details
        # With 2 points, correlation is always ±1 or None
        assert result.details["predictor"] is not None

    def test_pearson_r_mixed_data_types(self):
        """Test with mixed numeric types (int, float)."""
        metric = PearsonR()
        X = pl.LazyFrame(
            {
                "int_col": [1, 2, 3, 4, 5],
                "float_col": [1.0, 2.5, 3.2, 4.1, 5.3],
            }
        )
        y = pl.Series("target", [10, 20, 30, 40, 50])

        result = metric(X, y)

        assert len(result.details) == 2
        assert result.details["int_col"] is not None
        assert result.details["float_col"] is not None
        assert result.details["int_col"] == pytest.approx(1.0, abs=1e-6)
        assert result.details["float_col"] > 0.9  # Should be highly correlated

    def test_pearson_r_name_attribute(self):
        """Test that the metric has the correct name attribute."""
        metric = PearsonR()
        assert metric.name == "pearson_r"

    def test_pearson_r_correlation_returns_none_value(self, monkeypatch):
        """Test when pl.corr returns None (edge case)."""
        metric = PearsonR()
        X = pl.LazyFrame({"predictor": [1.0, 2.0, 3.0]})
        y = pl.Series("target", [1.0, 2.0, 3.0])

        # Mock the item() method to return None
        original_select = pl.DataFrame.select

        def mock_select(self, *args, **kwargs):
            result_df = original_select(self, *args, **kwargs)
            # Create a mock that returns None for item()
            if args and "corr" in str(args):

                class MockResult:
                    def item(self):
                        return None

                return MockResult()
            return result_df

        monkeypatch.setattr(pl.DataFrame, "select", mock_select)

        result = metric(X, y)

        assert "predictor" in result.details
        assert result.details["predictor"] is None
