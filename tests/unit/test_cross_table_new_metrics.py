"""Tests for join_key_uniqueness and cardinality_ratio metrics."""

import polars as pl
import pytest

from quivra.metrics.cross_table import cardinality_ratio, join_key_uniqueness


class TestJoinKeyUniqueness:
    """Test join_key_uniqueness metric."""

    def test_left_side_fully_unique(self):
        """Test left side with fully unique keys."""
        df = pl.LazyFrame(
            {"order_id": [1, 2, 3, 4, 5], "customer_id": [101, 102, 103, 104, 105]}
        )

        result = join_key_uniqueness(df, columns=["order_id"], side="left")

        assert result.value == 1.0
        assert result.details["left_uniqueness"]["ratio"] == 1.0
        assert result.details["left_uniqueness"]["duplicate_count"] == 0
        assert result.details["passed_threshold"] is True

    def test_left_side_with_duplicates(self):
        """Test left side with duplicate keys."""
        df = pl.LazyFrame(
            {
                "customer_id": [101, 101, 102, 102, 103],  # 2 customers with duplicates
                "order_id": [1, 2, 3, 4, 5],
            }
        )

        result = join_key_uniqueness(
            df, columns=["customer_id"], side="left", threshold=0.8
        )

        # 3 unique out of 5 total = 0.6
        assert result.value == 0.6
        assert result.details["left_uniqueness"]["unique_count"] == 3
        assert result.details["left_uniqueness"]["duplicate_count"] == 2
        assert result.details["passed_threshold"] is False  # Below 0.8 threshold

    def test_composite_key_uniqueness(self):
        """Test composite key (multiple columns)."""
        df = pl.LazyFrame(
            {"region_id": [1, 1, 2, 2, 3], "product_id": [100, 200, 100, 200, 100]}
        )

        result = join_key_uniqueness(
            df, columns=["region_id", "product_id"], side="left"
        )

        # All combinations are unique
        assert result.value == 1.0
        assert result.details["left_uniqueness"]["ratio"] == 1.0

    def test_both_sides_uniqueness(self):
        """Test uniqueness check on both sides."""
        child_df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3, 4, 5],
                "customer_id": [101, 101, 102, 103, 104],  # customer_id has duplicates
            }
        )

        parent_df = pl.LazyFrame(
            {
                "customer_id": [101, 102, 103, 104, 105],
                "name": ["Alice", "Bob", "Charlie", "David", "Eve"],
            }
        )

        result = join_key_uniqueness(
            child_df,
            columns=["customer_id"],
            side="both",
            references={"customers": parent_df},
            parent="customers",
        )

        # Parent is fully unique (1.0), child is 0.8 (4/5)
        # Minimum of the two
        assert result.value == 0.8
        assert result.details["left_uniqueness"]["ratio"] == 0.8
        assert result.details["right_uniqueness"]["ratio"] == 1.0

    def test_right_side_only(self):
        """Test checking parent table uniqueness only."""
        child_df = pl.LazyFrame({"order_id": [1, 2, 3]})

        parent_df = pl.LazyFrame(
            {
                "customer_id": [101, 101, 102],  # Has duplicates
                "name": ["Alice", "Alice2", "Bob"],
            }
        )

        result = join_key_uniqueness(
            child_df,
            columns=["customer_id"],
            side="right",
            references={"customers": parent_df},
            parent="customers",
            parent_columns=["customer_id"],
        )

        # 2 unique out of 3 = 0.6667
        assert 0.66 < result.value < 0.67
        assert "right_uniqueness" in result.details
        assert "left_uniqueness" not in result.details

    def test_different_parent_columns(self):
        """Test when parent uses different column names."""
        child_df = pl.LazyFrame({"cust_id": [101, 102, 103]})

        parent_df = pl.LazyFrame(
            {
                "customer_id": [101, 102, 103, 104],
                "name": ["Alice", "Bob", "Charlie", "David"],
            }
        )

        result = join_key_uniqueness(
            child_df,
            columns=["cust_id"],
            side="right",
            references={"customers": parent_df},
            parent="customers",
            parent_columns=["customer_id"],
        )

        assert result.value == 1.0  # Parent is fully unique

    def test_missing_parent_error(self):
        """Test error when parent table not found."""
        df = pl.LazyFrame({"order_id": [1, 2, 3]})

        result = join_key_uniqueness(
            df, columns=["customer_id"], side="right", parent="missing_table"
        )

        assert result.value is None
        assert "not found" in result.error

    def test_invalid_side_error(self):
        """Test error for invalid side parameter."""
        df = pl.LazyFrame({"order_id": [1, 2, 3]})

        result = join_key_uniqueness(df, columns=["order_id"], side="invalid")

        assert result.value is None
        assert "Invalid side" in result.error


class TestCardinalityRatio:
    """Test cardinality_ratio metric."""

    def test_one_to_one_relationship(self):
        """Test one-to-one relationship (ratio ≈ 1.0)."""
        child_df = pl.LazyFrame(
            {"order_id": [1, 2, 3, 4, 5], "customer_id": [101, 102, 103, 104, 105]}
        )

        parent_df = pl.LazyFrame(
            {
                "customer_id": [101, 102, 103, 104, 105],
                "name": ["Alice", "Bob", "Charlie", "David", "Eve"],
            }
        )

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
        )

        assert result.value == 1.0
        assert result.details["child_count"] == 5
        assert result.details["distinct_fk_count"] == 5
        assert result.details["relationship_type"] == "one-to-one"

    def test_one_to_many_relationship(self):
        """Test one-to-many relationship (ratio > 1.0)."""
        child_df = pl.LazyFrame(
            {
                "order_id": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
                "customer_id": [101, 101, 101, 102, 102, 103, 103, 103, 103, 104],
            }
        )

        parent_df = pl.LazyFrame(
            {
                "customer_id": [101, 102, 103, 104],
                "name": ["Alice", "Bob", "Charlie", "David"],
            }
        )

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
        )

        # 10 orders / 4 customers = 2.5 orders per customer
        assert result.value == 2.5
        assert result.details["child_count"] == 10
        assert result.details["distinct_fk_count"] == 4
        assert result.details["average_children_per_parent"] == 2.5
        assert "one-to-many" in result.details["relationship_type"]

    def test_high_cardinality(self):
        """Test high one-to-many relationship."""
        # Each of 3 customers has many orders
        customer_ids = [101] * 50 + [102] * 75 + [103] * 100
        child_df = pl.LazyFrame(
            {"order_id": range(1, len(customer_ids) + 1), "customer_id": customer_ids}
        )

        parent_df = pl.LazyFrame(
            {"customer_id": [101, 102, 103], "name": ["Alice", "Bob", "Charlie"]}
        )

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
        )

        # 225 orders / 3 customers = 75.0
        assert result.value == 75.0
        assert result.details["relationship_type"] == "one-to-many (medium)"

    def test_with_null_fks_ignored(self):
        """Test that null FKs are ignored by default."""
        child_df = pl.LazyFrame(
            {"order_id": [1, 2, 3, 4, 5], "customer_id": [101, 101, None, None, 102]}
        )

        parent_df = pl.LazyFrame({"customer_id": [101, 102], "name": ["Alice", "Bob"]})

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
            ignore_nulls=True,
        )

        # Only 3 non-null orders / 2 customers = 1.5
        assert result.value == 1.5
        assert result.details["child_count"] == 3

    def test_with_null_fks_included(self):
        """Test when null FKs are included in calculation."""
        child_df = pl.LazyFrame(
            {"order_id": [1, 2, 3, 4, 5], "customer_id": [101, 101, None, None, 102]}
        )

        parent_df = pl.LazyFrame({"customer_id": [101, 102], "name": ["Alice", "Bob"]})

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
            ignore_nulls=False,
        )

        # All 5 orders (including nulls) / 3 distinct FKs (101, 102, None) = 1.6667
        assert 1.66 < result.value < 1.67

    def test_unreferenced_parents_do_not_change_the_ratio(self):
        """Was named `test_incomplete_relationship` and documented as
        "(ratio < 1.0)" while asserting 1.0 - the ratio cannot go below 1 for a
        non-empty child, and the docstring that claimed otherwise misled this
        test. Coverage of the parent is the real question, and it is in
        `details['parent_coverage']`."""
        child_df = pl.LazyFrame({"order_id": [1, 2], "customer_id": [101, 102]})

        parent_df = pl.LazyFrame(
            {
                "customer_id": [101, 102, 103, 104, 105],  # Many parents
                "name": ["Alice", "Bob", "Charlie", "David", "Eve"],
            }
        )

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
        )

        # 2 orders / 2 distinct customers = 1.0
        assert result.value == 1.0
        # ...and 2 of the 5 customers are referenced, which is what the old
        # test name was reaching for.
        assert result.details["parent_coverage"] == 0.4

    def test_no_child_records(self):
        """Test when child table is empty."""
        child_df = pl.LazyFrame(
            {"order_id": [], "customer_id": []},
            schema={"order_id": pl.Int64, "customer_id": pl.Int64},
        )

        parent_df = pl.LazyFrame(
            {"customer_id": [101, 102, 103], "name": ["Alice", "Bob", "Charlie"]}
        )

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={"customers": parent_df},
            parent="customers",
            parent_column="customer_id",
        )

        assert result.value == 0.0
        assert result.details["child_count"] == 0

    def test_missing_parent_error(self):
        """Test error when parent table not found."""
        child_df = pl.LazyFrame({"order_id": [1, 2, 3], "customer_id": [101, 102, 103]})

        result = cardinality_ratio(
            child_df,
            column="customer_id",
            references={},
            parent="missing_table",
            parent_column="customer_id",
        )

        assert result.value is None
        assert "not found" in result.error
