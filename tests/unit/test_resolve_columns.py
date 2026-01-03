# tests/unit/test_resolve_columns.py
"""Tests for the resolve_columns() helper function."""

import polars as pl
import pytest

from quivra.views.strategies import ColumnGlobalStrategy


@pytest.fixture
def sample_df():
    """Create a sample dataframe for testing."""
    return pl.LazyFrame(
        {
            "id": [1, 2, 3],
            "timestamp": ["2024-01-01", "2024-01-02", "2024-01-03"],
            "metric_a": [10, 20, 30],
            "metric_b": [100, 200, 300],
            "metric_c": [5, 10, 15],
            "other_col": ["x", "y", "z"],
        }
    )


class TestResolveColumnsBasic:
    """Test basic functionality of resolve_columns()."""

    def test_no_filters_returns_all_columns(self, sample_df):
        """When no filters specified, all columns should be returned."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(sample_df, columns=None, exclude_columns=None)

        expected = ["id", "timestamp", "metric_a", "metric_b", "metric_c", "other_col"]
        assert result == expected

    def test_include_filter_single_column(self, sample_df):
        """Include filter with single column name."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=["metric_a"], exclude_columns=None
        )

        assert result == ["metric_a"]

    def test_include_filter_multiple_columns(self, sample_df):
        """Include filter with multiple column names."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=["metric_a", "metric_b"], exclude_columns=None
        )

        assert set(result) == {"metric_a", "metric_b"}

    def test_exclude_filter_single_column(self, sample_df):
        """Exclude filter removes specified column."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=None, exclude_columns=["other_col"]
        )

        expected = ["id", "timestamp", "metric_a", "metric_b", "metric_c"]
        assert result == expected

    def test_exclude_filter_multiple_columns(self, sample_df):
        """Exclude filter removes multiple columns."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=None, exclude_columns=["id", "timestamp"]
        )

        expected = ["metric_a", "metric_b", "metric_c", "other_col"]
        assert result == expected

    def test_include_and_exclude_filters(self, sample_df):
        """Include filter applied first, then exclude filter."""
        strategy = ColumnGlobalStrategy()
        # Include metrics, then exclude metric_b
        result = strategy.resolve_columns(
            sample_df,
            columns=["metric_a", "metric_b", "metric_c"],
            exclude_columns=["metric_b"],
        )

        assert set(result) == {"metric_a", "metric_c"}


class TestResolveColumnsRegex:
    """Test regex pattern matching in resolve_columns()."""

    def test_include_regex_pattern(self, sample_df):
        """Regex pattern in include filter."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=["^metric_.*"], exclude_columns=None
        )

        assert set(result) == {"metric_a", "metric_b", "metric_c"}

    def test_exclude_regex_pattern(self, sample_df):
        """Regex pattern in exclude filter."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=None, exclude_columns=["^metric_.*"]
        )

        assert set(result) == {"id", "timestamp", "other_col"}

    def test_regex_pattern_with_alternation(self, sample_df):
        """Regex with alternation (|) operator."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=["^(metric_a|metric_c)$"], exclude_columns=None
        )

        assert set(result) == {"metric_a", "metric_c"}

    def test_regex_pattern_case_sensitive(self, sample_df):
        """Regex patterns are case-sensitive."""
        strategy = ColumnGlobalStrategy()
        # Pattern for uppercase should not match lowercase columns
        result = strategy.resolve_columns(
            sample_df, columns=["^METRIC_.*"], exclude_columns=None
        )

        assert result == []


class TestResolveColumnsProtected:
    """Test protected columns functionality."""

    def test_protected_columns_always_included(self, sample_df):
        """Protected columns appear in result even with include filter."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df,
            columns=["metric_a"],
            exclude_columns=None,
            protected_columns={"id", "timestamp"},
        )

        # Protected columns come first, then filtered columns
        assert result[:2] == ["id", "timestamp"]
        assert "metric_a" in result
        assert len(result) == 3

    def test_protected_columns_not_excluded(self, sample_df):
        """Protected columns remain even when excluded."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df,
            columns=None,
            exclude_columns=["id", "timestamp"],
            protected_columns={"id", "timestamp"},
        )

        # Protected columns should be present
        assert "id" in result
        assert "timestamp" in result
        # Other columns should also be present (only id/timestamp were excluded)
        assert "metric_a" in result

    def test_protected_columns_order(self, sample_df):
        """Protected columns appear first in the result."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df,
            columns=["metric_a", "metric_b"],
            exclude_columns=None,
            protected_columns={"timestamp", "id"},  # Set order doesn't matter
        )

        # Protected columns come first (as list, so order is preserved)
        protected_part = result[:2]
        assert set(protected_part) == {"timestamp", "id"}
        # Filtered columns come after
        assert set(result[2:]) == {"metric_a", "metric_b"}


class TestResolveColumnsSubset:
    """Test column_subset parameter."""

    def test_column_subset_limits_scope(self, sample_df):
        """column_subset parameter limits which columns are considered."""
        strategy = ColumnGlobalStrategy()
        # Only consider metric columns
        subset = ["metric_a", "metric_b", "metric_c"]
        result = strategy.resolve_columns(
            sample_df, columns=None, exclude_columns=None, column_subset=subset
        )

        assert result == subset

    def test_column_subset_with_include_filter(self, sample_df):
        """Include filter applies within the subset."""
        strategy = ColumnGlobalStrategy()
        subset = ["metric_a", "metric_b", "metric_c"]
        result = strategy.resolve_columns(
            sample_df,
            columns=["metric_a"],
            exclude_columns=None,
            column_subset=subset,
        )

        assert result == ["metric_a"]

    def test_column_subset_with_exclude_filter(self, sample_df):
        """Exclude filter applies within the subset."""
        strategy = ColumnGlobalStrategy()
        subset = ["metric_a", "metric_b", "metric_c"]
        result = strategy.resolve_columns(
            sample_df,
            columns=None,
            exclude_columns=["metric_b"],
            column_subset=subset,
        )

        assert set(result) == {"metric_a", "metric_c"}

    def test_column_subset_ignores_other_columns(self, sample_df):
        """Columns outside subset are not considered even with broad filter."""
        strategy = ColumnGlobalStrategy()
        subset = ["metric_a", "metric_b"]
        # Try to include all columns - should only get subset
        result = strategy.resolve_columns(
            sample_df,
            columns=["^.*"],  # Regex matching all
            exclude_columns=None,
            column_subset=subset,
        )

        assert set(result) == {"metric_a", "metric_b"}


class TestResolveColumnsEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_result_from_filters(self, sample_df):
        """Filters that result in no columns return empty list."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=["nonexistent_col"], exclude_columns=None
        )

        assert result == []

    def test_exclude_all_columns(self, sample_df):
        """Excluding all columns returns empty list."""
        strategy = ColumnGlobalStrategy()
        all_cols = sample_df.collect_schema().names()
        result = strategy.resolve_columns(
            sample_df, columns=None, exclude_columns=all_cols
        )

        assert result == []

    def test_string_column_normalized_to_list(self, sample_df):
        """Single string column pattern is accepted (matches BaseStrategyOptions)."""
        strategy = ColumnGlobalStrategy()
        # resolve_columns accepts str | list[str] | None
        result = strategy.resolve_columns(
            sample_df, columns="metric_a", exclude_columns=None
        )

        assert result == ["metric_a"]

    def test_string_exclude_normalized_to_list(self, sample_df):
        """Single string exclude pattern is accepted."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df, columns=None, exclude_columns="other_col"
        )

        assert "other_col" not in result
        assert len(result) == 5  # All except other_col

    def test_empty_dataframe(self):
        """Empty dataframe with no columns."""
        strategy = ColumnGlobalStrategy()
        empty_df = pl.LazyFrame()
        result = strategy.resolve_columns(empty_df, columns=None, exclude_columns=None)

        assert result == []

    def test_protected_with_empty_subset(self, sample_df):
        """Protected columns returned even when subset is empty."""
        strategy = ColumnGlobalStrategy()
        result = strategy.resolve_columns(
            sample_df,
            columns=None,
            exclude_columns=None,
            protected_columns={"id"},
            column_subset=[],  # Empty subset
        )

        # Only protected columns should be returned
        assert result == ["id"]


class TestResolveColumnsIntegration:
    """Integration tests showing real-world usage patterns."""

    def test_grouped_strategy_pattern(self, sample_df):
        """Simulate GroupedColumnIterativeStrategy usage."""
        strategy = ColumnGlobalStrategy()
        # Structural columns that must be preserved
        structural = {"id", "timestamp"}

        result = strategy.resolve_columns(
            sample_df,
            columns=["^metric_.*"],  # Only metrics
            exclude_columns=None,
            protected_columns=structural,
        )

        # Structural columns first
        assert result[:2] == ["id", "timestamp"]
        # Then filtered metric columns
        assert set(result[2:]) == {"metric_a", "metric_b", "metric_c"}

    def test_range_slice_pattern(self, sample_df):
        """Simulate BaseRangeSliceStrategy usage."""
        strategy = ColumnGlobalStrategy()
        # Simulate column_range slice: "metric_a,metric_c"
        range_cols = ["metric_a", "metric_b", "metric_c"]

        # Then apply filters within that range
        result = strategy.resolve_columns(
            sample_df,
            columns=None,
            exclude_columns=["metric_b"],
            column_subset=range_cols,
        )

        assert set(result) == {"metric_a", "metric_c"}
