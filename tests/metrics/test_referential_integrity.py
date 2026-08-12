# tests/metrics/test_referential_integrity.py
"""Tests for referential integrity metrics."""

import polars as pl
import pytest

from quivra.metrics.cross_table import (
    composite_key_unique,
    referential_integrity_percentage,
)
from quivra.metrics.cross_table import (
    referential_integrity_legacy as referential_integrity,
)


class TestCompositeKeyUnique:
    """Tests for composite_key_unique metric."""

    def test_unique_composite_key(self):
        """Test with all unique composite keys."""
        df = pl.LazyFrame({"col_a": [1, 2, 3], "col_b": ["x", "y", "z"]})
        result = composite_key_unique(df, columns=["col_a", "col_b"])
        assert result.value == 0  # No duplicates

    def test_duplicate_composite_key(self):
        """Test with duplicate composite keys."""
        df = pl.LazyFrame({"col_a": [1, 1, 2], "col_b": ["x", "x", "y"]})
        result = composite_key_unique(df, columns=["col_a", "col_b"])
        assert result.value == 1  # 1 duplicate

    def test_missing_column(self):
        """Test with missing column."""
        df = pl.LazyFrame({"col_a": [1, 2, 3]})
        result = composite_key_unique(df, columns=["col_a", "missing"])
        assert result.value is None
        assert "Missing columns" in result.error


class TestReferentialIntegrity:
    """Tests for referential_integrity metric."""

    def test_all_fks_valid(self):
        """Test when all FK values exist in parent."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3],
                "customer_id": ["C001", "C002", "C001"],
            }
        )
        parent_values = ["C001", "C002", "C003"]
        result = referential_integrity(
            df, fk_column="customer_id", parent_values=parent_values
        )
        assert result.value == 0  # No orphans
        assert result.details["orphan_count"] == 0
        assert result.details["orphan_percentage"] == 0.0

    def test_orphan_fk_detected(self):
        """Test detection of orphan FK values."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3, 4],
                "customer_id": ["C001", "C002", "C999", "C888"],
            }
        )
        parent_values = ["C001", "C002", "C003"]
        result = referential_integrity(
            df, fk_column="customer_id", parent_values=parent_values
        )
        assert result.value == 2  # C999 and C888 are orphans
        assert "C999" in result.details["orphan_values"]
        assert "C888" in result.details["orphan_values"]

    def test_null_fks_ignored_by_default(self):
        """Test that null FK values are ignored by default."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3],
                "customer_id": ["C001", None, "C999"],
            }
        )
        parent_values = ["C001", "C002"]
        result = referential_integrity(
            df, fk_column="customer_id", parent_values=parent_values
        )
        # Only C001 and C999 are considered (null is ignored)
        # C999 is orphan
        assert result.value == 1
        assert result.details["total_unique_fk_values"] == 2

    def test_null_fks_counted_when_not_ignored(self):
        """Test that null FK values are counted when ignore_nulls=False."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3],
                "customer_id": ["C001", None, "C002"],
            }
        )
        parent_values = ["C001", "C002"]
        result = referential_integrity(
            df, fk_column="customer_id", parent_values=parent_values, ignore_nulls=False
        )
        # C001, C002, and None are unique FKs
        # None is not in parent_values, so it's an orphan
        assert result.value == 1
        assert result.details["total_unique_fk_values"] == 3

    def test_missing_fk_column(self):
        """Test error when FK column doesn't exist."""
        df = pl.LazyFrame({"order_id": [1, 2, 3]})
        result = referential_integrity(
            df, fk_column="customer_id", parent_values=["C001"]
        )
        assert result.value is None
        assert "not found" in result.error

    def test_empty_parent_values(self):
        """Test when parent_values is empty."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2],
                "customer_id": ["C001", "C002"],
            }
        )
        result = referential_integrity(df, fk_column="customer_id", parent_values=[])
        # All FKs are orphans since no valid parent values
        assert result.value == 2

    def test_integer_fk_values(self):
        """Test with integer FK values."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3],
                "product_id": [101, 102, 999],
            }
        )
        parent_values = [101, 102, 103]
        result = referential_integrity(
            df, fk_column="product_id", parent_values=parent_values
        )
        assert result.value == 1  # 999 is orphan


class TestReferentialIntegrityPercentage:
    """Tests for referential_integrity_percentage metric."""

    def test_all_valid_returns_zero(self):
        """Test returns 0% when all FKs are valid."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3, 4],
                "customer_id": ["C001", "C002", "C001", "C002"],
            }
        )
        parent_values = ["C001", "C002"]
        result = referential_integrity_percentage(
            df, fk_column="customer_id", parent_values=parent_values
        )
        assert result.value == 0.0

    def test_partial_orphans(self):
        """Test percentage calculation with some orphans."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3, 4],
                "customer_id": ["C001", "C999", "C001", "C888"],
            }
        )
        parent_values = ["C001", "C002"]
        result = referential_integrity_percentage(
            df, fk_column="customer_id", parent_values=parent_values
        )
        # 2 out of 4 rows have orphan FKs = 50%
        assert result.value == 50.0
        assert result.details["total_rows"] == 4
        assert result.details["orphan_rows"] == 2

    def test_all_orphans(self):
        """Test 100% when all FKs are orphans."""
        df = pl.LazyFrame(
            {
                "order_id": [1, 2],
                "customer_id": ["X001", "X002"],
            }
        )
        parent_values = ["C001", "C002"]
        result = referential_integrity_percentage(
            df, fk_column="customer_id", parent_values=parent_values
        )
        assert result.value == 100.0

    def test_empty_dataframe(self):
        """Test with empty DataFrame."""
        df = pl.LazyFrame(
            {
                "order_id": [],
                "customer_id": [],
            },
            schema={"order_id": pl.Int64, "customer_id": pl.String},
        )
        parent_values = ["C001"]
        result = referential_integrity_percentage(
            df, fk_column="customer_id", parent_values=parent_values
        )
        assert result.value == 0.0
        assert result.details["total_rows"] == 0
