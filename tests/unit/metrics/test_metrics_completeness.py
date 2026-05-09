"""Tests for completeness metrics."""

import os
import sys

import polars as pl
import pytest

import quivra

# Add src to path to allow imports
sys.path.append(
    os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../src"))
)

# Explicitly import metrics to ensure registration
from metrics import completeness
from quivra.config import RootConfig
from quivra.metric_loader import discover_and_load_all_metrics
from quivra.registry import metric


# Discover and load all metrics before running tests
@pytest.fixture(scope="function", autouse=True)
def load_metrics():
    """Discover and load all metrics before tests run."""
    from quivra import registry as _registry

    # Skip expensive loader if core metrics are already registered
    if "duplicate_row_count" not in _registry.get_all_metrics():
        discover_and_load_all_metrics(current_config=RootConfig())


class TestDuplicateRowCount:
    """Tests for duplicate_row_count metric."""

    def test_no_duplicates(self):
        """Test with all unique rows."""
        df = pl.LazyFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        duplicate_count_metric = metric("duplicate_row_count")
        result = duplicate_count_metric(df)
        assert result.value == 0

    def test_all_duplicates(self):
        """Test with all rows being duplicates."""
        df = pl.LazyFrame({"a": [1, 1, 1], "b": ["x", "x", "x"]})
        duplicate_count_metric = metric("duplicate_row_count")
        result = duplicate_count_metric(df)
        # All 3 rows are identical, so 2 are duplicates (keeping first)
        assert result.value == 2

    def test_some_duplicates(self):
        """Test with some duplicate rows."""
        df = pl.LazyFrame({"a": [1, 2, 1, 3, 2], "b": ["x", "y", "x", "z", "y"]})
        duplicate_count_metric = metric("duplicate_row_count")
        result = duplicate_count_metric(df)
        # Rows: (1,x), (2,y), (1,x), (3,z), (2,y)
        # Unique: (1,x), (2,y), (3,z) = 3 unique
        # Total: 5 rows
        # Duplicates: 5 - 3 = 2
        assert result.value == 2

    def test_empty_dataframe(self):
        """Test with empty DataFrame."""
        df = pl.LazyFrame({"a": [], "b": []}, schema={"a": pl.Int64, "b": pl.String})
        duplicate_count_metric = metric("duplicate_row_count")
        result = duplicate_count_metric(df)
        assert result.value == 0

    def test_single_row(self):
        """Test with single row."""
        df = pl.LazyFrame({"a": [1], "b": ["x"]})
        duplicate_count_metric = metric("duplicate_row_count")
        result = duplicate_count_metric(df)
        assert result.value == 0

    def test_with_nulls(self):
        """Test that null values are handled correctly in duplicate detection."""
        df = pl.LazyFrame({"a": [1, None, 1, None], "b": ["x", "y", "x", "y"]})
        duplicate_count_metric = metric("duplicate_row_count")
        result = duplicate_count_metric(df)
        # Rows: (1,x), (null,y), (1,x), (null,y)
        # Unique: (1,x), (null,y) = 2 unique
        # Total: 4 rows
        # Duplicates: 4 - 2 = 2
        assert result.value == 2


class TestColumnCardinality:
    """Tests for column_cardinality metric."""

    def test_all_unique(self):
        """Test column with all unique values."""
        df = pl.LazyFrame({"col": [1, 2, 3, 4, 5]})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        assert result.value == 5

    def test_all_same(self):
        """Test column with all same values."""
        df = pl.LazyFrame({"col": [1, 1, 1, 1]})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        assert result.value == 1

    def test_mixed_cardinality(self):
        """Test column with mixed unique/duplicate values."""
        df = pl.LazyFrame({"col": [1, 2, 2, 3, 3, 3, 4]})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        # Unique values: 1, 2, 3, 4 = 4 distinct
        assert result.value == 4

    def test_with_nulls(self):
        """Test that nulls are counted as a distinct value."""
        df = pl.LazyFrame({"col": [1, 2, None, None, 3]})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        # Unique values: 1, 2, null, 3 = 4 distinct (including null)
        assert result.value == 4

    def test_empty_column(self):
        """Test with empty column."""
        df = pl.LazyFrame({"col": []}, schema={"col": pl.Int64})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        assert result.value == 0

    def test_single_value(self):
        """Test with single value."""
        df = pl.LazyFrame({"col": [42]})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        assert result.value == 1

    def test_string_column(self):
        """Test cardinality with string column."""
        df = pl.LazyFrame({"col": ["a", "b", "a", "c", "b", "d"]})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        # Unique: a, b, c, d = 4
        assert result.value == 4

    def test_only_nulls(self):
        """Test column with only null values."""
        df = pl.LazyFrame({"col": [None, None, None]}, schema={"col": pl.Int64})
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        # Only one distinct value: null
        assert result.value == 1

    def test_no_columns(self):
        """Test with DataFrame that has no columns."""
        df = pl.LazyFrame()
        cardinality_metric = metric("column_cardinality")
        result = cardinality_metric(df)
        assert result.value == 0


class TestCompletenessExceptions:
    """Tests for exception handling in completeness metrics."""

    def test_duplicate_row_count_with_exception(self, monkeypatch):
        """Test DuplicateRowCount error handling."""
        from metrics.completeness import DuplicateRowCount

        metric_instance = DuplicateRowCount()

        # Create a mock LazyFrame that raises an exception
        class BadLazyFrame:
            def collect(self):
                raise RuntimeError("Simulated collection failure")

            def unique(self):
                return self

        result = metric_instance(BadLazyFrame())
        # Should return None on error
        assert result.value is None

    def test_column_cardinality_with_exception(self, monkeypatch):
        """Test ColumnCardinality error handling."""
        from metrics.completeness import ColumnCardinality

        metric_instance = ColumnCardinality()

        # Create a DataFrame with a problematic column
        df = pl.LazyFrame({"col": [1, 2, 3]})

        # Mock the n_unique method to raise an exception
        original_collect_schema = pl.LazyFrame.collect_schema

        def mock_collect_schema(self):
            schema = original_collect_schema(self)
            return schema

        # Patch collect to raise exception
        original_collect = pl.LazyFrame.collect

        def mock_collect(self):
            result = original_collect(self)
            # Patch the series to_series to raise
            original_to_series = result.to_series

            def bad_to_series():
                raise RuntimeError("Simulated n_unique failure")

            result.to_series = bad_to_series
            return result

        monkeypatch.setattr(pl.LazyFrame, "collect", mock_collect)

        result = metric_instance(df)
        # Should return None on error
        assert result.value is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
