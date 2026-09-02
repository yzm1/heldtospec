"""Tests for join_key_uniqueness and cardinality_ratio metrics."""

import polars as pl

from heldtospec.metrics.cross_table import cardinality_ratio, join_key_uniqueness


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


class TestTheThresholdParameterActuallyGates:
    """`join_key_uniqueness` took a parameter named `threshold`, computed
    `details['passed_threshold']` from it, and then returned the ratio anyway
    with no error::

        threshold=1.0, ratio 0.6667 -> passed_threshold False, error None, exit 0

    A parameter named `threshold` that never fails anything is the worst shape
    for a data-quality tool: the user wrote a gate and the run passed.
    """

    def _run(self, threshold=None):
        from heldtospec.metrics.cross_table import join_key_uniqueness

        frame = pl.LazyFrame({"a": [1, 1, 2], "b": ["x", "x", "y"]})
        return join_key_uniqueness(
            frame, columns=["a", "b"], side="left", threshold=threshold
        )

    def test_an_unmet_threshold_is_an_error(self):
        result = self._run(threshold=1.0)
        assert result.error is not None
        assert "0.6667" in result.error
        assert "1.0" in result.error

    def test_a_met_threshold_is_silent(self):
        """The case that must stay quiet."""
        result = self._run(threshold=0.5)
        assert result.error is None
        assert result.details["passed_threshold"] is True

    def test_omitting_the_threshold_keeps_the_old_reporting_behaviour(self):
        """Existing configs that never set it must not start failing."""
        result = self._run(threshold=None)
        assert result.error is None
        assert result.value == 0.6667

    def test_passed_threshold_is_still_measured_against_one(self):
        """Anything reading that flag is unaffected by the new default."""
        assert self._run(threshold=None).details["passed_threshold"] is False
        assert self._run(threshold=None).details["threshold"] == 1.0

    def test_the_value_is_unchanged_either_way(self):
        assert self._run(None).value == self._run(1.0).value == 0.6667

    def test_the_registered_default_matches_the_signature(self):
        """A metadata default that drifts from the signature is its own bug."""
        import inspect

        from heldtospec.metric_loader import discover_and_load_all_metrics
        from heldtospec.metrics.cross_table import join_key_uniqueness
        from heldtospec.registry import get_metric_metadata

        discover_and_load_all_metrics()
        declared = get_metric_metadata("join_key_uniqueness").parameters["threshold"]
        signature = inspect.signature(inspect.unwrap(join_key_uniqueness))
        assert declared["default"] == signature.parameters["threshold"].default


class TestAnEmptyTableHasNoUniquenessRatio:
    """`0/0` was reported as 0.0 - "every key is a duplicate" - which is false,
    and made an empty table fail a `min:` rule for the wrong reason. Its
    sibling `composite_key_unique` said 0 duplicates for the same input, which
    is true, so the two disagreed about the same table."""

    EMPTY = pl.LazyFrame({"a": [], "b": []}, schema={"a": pl.Int64, "b": pl.String})

    def test_the_ratio_is_undefined_rather_than_zero(self):
        from heldtospec.metrics.cross_table import join_key_uniqueness

        result = join_key_uniqueness(self.EMPTY, columns=["a", "b"], side="left")
        assert result.value is None
        assert result.details["left_uniqueness"]["ratio"] is None
        assert result.details["left_uniqueness"]["total_count"] == 0

    def test_the_sibling_metric_still_says_zero_duplicates(self):
        """Which is the true statement about an empty table."""
        from heldtospec.metrics.cross_table import composite_key_unique

        assert composite_key_unique(self.EMPTY, columns=["a", "b"]).value == 0

    def test_a_threshold_on_it_is_not_silently_skipped(self, caplog):
        """Since Finding 200 an unevaluable threshold warns instead of
        vanishing."""
        import logging

        from heldtospec.config import ThresholdRule
        from heldtospec.metrics.cross_table import join_key_uniqueness
        from heldtospec.validation.thresholds import check_thresholds

        value = join_key_uniqueness(self.EMPTY, columns=["a", "b"], side="left").value
        with caplog.at_level(logging.WARNING):
            violations = check_thresholds(
                [{"metric": "join_key_uniqueness", "value": value}],
                {"join_key_uniqueness": ThresholdRule(min=1.0)},
                {},
            )
        assert violations == []
        assert "was not evaluated" in caplog.text

    def test_a_non_empty_table_is_unaffected(self):
        from heldtospec.metrics.cross_table import join_key_uniqueness

        frame = pl.LazyFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        result = join_key_uniqueness(frame, columns=["a", "b"], side="left")
        assert result.value == 1.0
        assert result.details["left_uniqueness"]["ratio"] == 1.0


class TestTheTwoKeyMetricsAnswerFromOppositeEnds:
    """Same question, opposite direction and unit - documented in both
    docstrings now, and pinned here."""

    FRAME = pl.LazyFrame({"a": [1, 1, 2, 3], "b": ["x", "x", "y", "z"]})

    def test_composite_key_unique_counts_duplicates_so_lower_is_better(self):
        from heldtospec.metrics.cross_table import composite_key_unique

        assert composite_key_unique(self.FRAME, columns=["a", "b"]).value == 1

    def test_join_key_uniqueness_is_a_ratio_so_higher_is_better(self):
        from heldtospec.metrics.cross_table import join_key_uniqueness

        result = join_key_uniqueness(self.FRAME, columns=["a", "b"], side="left")
        assert result.value == 0.75

    def test_degrading_the_key_moves_them_in_opposite_directions(self):
        """The property, stated once."""
        from heldtospec.metrics.cross_table import (
            composite_key_unique,
            join_key_uniqueness,
        )

        worse = pl.LazyFrame({"a": [1, 1, 1, 1], "b": ["x", "x", "x", "x"]})
        assert composite_key_unique(worse, columns=["a", "b"]).value > (
            composite_key_unique(self.FRAME, columns=["a", "b"]).value
        )
        assert join_key_uniqueness(worse, columns=["a", "b"], side="left").value < (
            join_key_uniqueness(self.FRAME, columns=["a", "b"], side="left").value
        )

    def test_nulls_across_the_whole_key_read_as_duplicates_unless_ignored(self):
        from heldtospec.metrics.cross_table import composite_key_unique

        nulls = pl.LazyFrame({"a": [1, None, None], "b": ["x", None, None]})
        assert composite_key_unique(nulls, columns=["a", "b"]).value == 1
        assert (
            composite_key_unique(nulls, columns=["a", "b"], ignore_nulls=True).value
            == 0
        )
