from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from heldtospec.metrics.table_checks import (
    PrimaryKeyValid,
    column_order_check,
    freshness_check,
    partition_balance,
)


def test_column_order_check_strict_success():
    df = pl.LazyFrame({"a": [1], "b": [2], "c": [3]})
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 100.0


def test_column_order_check_strict_fail_order():
    df = pl.LazyFrame({"a": [1], "c": [3], "b": [2]})
    # Polars creation order might be preserved or not depending on dict iteration,
    # but usually it is. Let's assume it is for this test or use select to force it.
    df = df.select(["a", "c", "b"])

    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 0.0
    assert "mismatch" in result.error


def test_column_order_check_strict_fail_missing():
    df = pl.LazyFrame({"a": [1], "b": [2]})
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 0.0


def test_column_order_check_strict_fail_extra():
    df = pl.LazyFrame({"a": [1], "b": [2], "c": [3], "d": [4]})
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=True)
    assert result.value == 0.0


def test_column_order_check_non_strict_success():
    # Extra columns allowed, but relative order of a,b,c must be correct
    df = pl.LazyFrame({"x": [0], "a": [1], "b": [2], "y": [9], "c": [3]})
    df = df.select(["x", "a", "b", "y", "c"])

    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=False)
    assert result.value == 100.0


def test_column_order_check_non_strict_fail():
    # Relative order wrong
    df = pl.LazyFrame({"a": [1], "c": [3], "b": [2]})
    df = df.select(["a", "c", "b"])

    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=False)
    assert result.value == 0.0


def test_column_order_check_non_strict_missing_ok():
    # If a column is missing, it just checks relative order of present ones
    df = pl.LazyFrame({"a": [1], "c": [3]})
    df = df.select(["a", "c"])

    # Expected a, b, c. Present a, c. Order a->c is correct.
    result = column_order_check(df, expected_columns=["a", "b", "c"], strict=False)
    assert result.value == 100.0


def test_primary_key_valid_success():
    df = pl.LazyFrame({"id": [1, 2, 3], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    assert result.value == 0


def test_primary_key_valid_composite_success():
    df = pl.LazyFrame({"id1": [1, 1, 2], "id2": [1, 2, 1], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id1", "id2"])
    assert result.value == 0


def test_primary_key_valid_nulls():
    df = pl.LazyFrame({"id": [1, None, 3], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    assert result.value == 1
    assert result.details["null_count"] == 1


def test_primary_key_valid_duplicates():
    df = pl.LazyFrame({"id": [1, 1, 3], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    # 3 rows total, 2 unique (1, 3). Duplicates = 1.
    assert result.value == 1
    assert result.details["duplicate_count"] == 1


def test_primary_key_valid_both():
    df = pl.LazyFrame({"id": [1, 1, None], "val": ["a", "b", "c"]})
    metric = PrimaryKeyValid()
    result = metric(df, key_columns=["id"])
    # Nulls: 1 (row 3)
    # Duplicates: Total 3. Unique (1, None).
    # Wait, Polars unique() includes None as a value.
    # So unique values are {1, None}. Count is 2.
    # Duplicates = 3 - 2 = 1.
    # Total invalid = 1 (null) + 1 (duplicate) = 2.
    assert result.value == 2
    assert result.details["null_count"] == 1
    assert result.details["duplicate_count"] == 1


def test_primary_key_valid_composite():
    df = pl.LazyFrame(
        {
            "id1": [1, 1, 2, 2],
            "id2": [1, 2, 1, 1],  # (1,1), (1,2), (2,1), (2,1) -> Duplicate (2,1)
        }
    )
    check = PrimaryKeyValid()
    result = check(df, key_columns=["id1", "id2"])
    # 4 total, 3 unique. 1 duplicate.
    assert result.value == 1


def test_freshness_check_fresh():
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame({"ts": [now - timedelta(minutes=10), now - timedelta(minutes=5)]})
    # Max age 1 hour (3600s). 5 mins is fresh.
    result = freshness_check(df, timestamp_col="ts", max_age_seconds=3600)
    assert result.value == 100.0
    assert result.details["age_seconds"] < 3600


def test_freshness_check_stale():
    now = datetime.now(timezone.utc)
    df = pl.LazyFrame({"ts": [now - timedelta(hours=2)]})
    # Max age 1 hour. 2 hours is stale.
    result = freshness_check(df, timestamp_col="ts", max_age_seconds=3600)
    assert result.value == 0.0
    assert result.details["age_seconds"] > 3600


def test_freshness_check_missing_col():
    df = pl.LazyFrame({"a": [1]})
    result = freshness_check(df, timestamp_col="ts", max_age_seconds=3600)
    assert result.value is None
    assert "not found" in result.error


def test_partition_balance_perfect():
    df = pl.LazyFrame(
        {"group": ["A", "A", "B", "B", "C", "C"], "val": [1, 2, 3, 4, 5, 6]}
    )
    result = partition_balance(df, partition_cols=["group"])
    # All groups have size 2. Min=2, Max=2. Ratio=1.0 -> 100.0
    assert result.value == 100.0
    assert result.details["min_size"] == 2
    assert result.details["max_size"] == 2


def test_partition_balance_imbalanced():
    df = pl.LazyFrame({"group": ["A", "A", "A", "B"], "val": [1, 2, 3, 4]})
    result = partition_balance(df, partition_cols=["group"])
    # A: 3, B: 1. Min=1, Max=3. Ratio=1/3 -> 33.333...
    assert abs(result.value - 33.333) < 0.01
    assert result.details["min_size"] == 1
    assert result.details["max_size"] == 3


def test_partition_balance_missing_col():
    df = pl.LazyFrame({"a": [1]})
    result = partition_balance(df, partition_cols=["group"])
    assert result.value is None
    assert "Missing" in result.error


def test_partition_balance_empty():
    df = pl.LazyFrame(
        {"group": [], "val": []}, schema={"group": pl.String, "val": pl.Int64}
    )
    result = partition_balance(df, partition_cols=["group"])
    # ASSERTED THE DEFECT: "Empty df -> 100.0" recorded a vacuous pass -
    # "perfectly balanced" is a false statement about a table with no rows,
    # and `min: 100` passed on it. There is no balance to report.
    assert result.value is None
    assert "undefined" in result.error


class TestPrimaryKeyValidCountsRowsNotTwice:
    """`null_count` counted every null-keyed row, and `duplicate_count` was
    `total - unique` over the whole column - and Polars' `unique()` treats
    nulls as equal to each other, so N null-keyed rows were counted N times as
    nulls and another N-1 times as duplicates::

        id = [None, None, 1]           3 rows, 2 of them bad  ->  returned 3
        id = [None, None, None, 5, 5]  5 rows, 4 of them bad  ->  returned 6

    The second reports more invalid rows than the table has rows. The
    docstring it replaced recorded the hazard - "Polars unique() handles nulls
    as values ... which might be tricky" - and did it anyway.
    """

    def _invalid(self, ids):
        from heldtospec.metrics.table_checks import PrimaryKeyValid

        frame = pl.LazyFrame({"id": ids}, schema={"id": pl.Int64})
        return PrimaryKeyValid()(frame, key_columns=["id"])

    @pytest.mark.parametrize(
        ("ids", "expected"),
        [
            ([1, 2, 3], 0),
            ([1, 1, 2], 1),
            ([None, 1, 2], 1),
            ([None, None, 1], 2),
            ([None, None, None, 5, 5], 4),
            ([None, None, None], 3),
            ([1, 1, 1], 2),
        ],
    )
    def test_the_count_is_the_number_of_offending_rows(self, ids, expected):
        assert self._invalid(ids).value == expected

    @pytest.mark.parametrize(
        "ids",
        [
            [1, 2, 3],
            [None, None, 1],
            [None, None, None, 5, 5],
            [None, None, None],
            [1, 1, 1],
            [None, 1, 1, 2, None],
        ],
    )
    def test_it_never_exceeds_the_number_of_rows(self, ids):
        """The property, stated once: a count of bad rows cannot be larger
        than the table."""
        assert self._invalid(ids).value <= len(ids)

    def test_a_clean_key_stays_quiet(self):
        """The case that must not move."""
        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        value = self._invalid([1, 2, 3]).value
        assert not check_thresholds(
            [{"metric": "primary_key_valid", "value": value}],
            {"primary_key_valid": ThresholdRule(max=0)},
            {},
        )

    def test_a_broken_key_trips_a_max_rule(self):
        from heldtospec.config import ThresholdRule
        from heldtospec.validation.thresholds import check_thresholds

        value = self._invalid([None, None, 1]).value
        assert check_thresholds(
            [{"metric": "primary_key_valid", "value": value}],
            {"primary_key_valid": ThresholdRule(max=0)},
            {},
        )

    def test_a_composite_key_is_unaffected(self):
        from heldtospec.metrics.table_checks import PrimaryKeyValid

        frame = pl.LazyFrame({"a": [1, 1, 2], "b": ["x", "y", "x"]})
        assert PrimaryKeyValid()(frame, key_columns=["a", "b"]).value == 0


class TestPartitionBalanceRangeIsWhatItSays:
    def _balance(self, groups):
        from heldtospec.metrics.table_checks import partition_balance

        return partition_balance(pl.LazyFrame({"p": groups}), partition_cols=["p"])

    def test_even_groups_score_one_hundred(self):
        assert self._balance(["a", "a", "b", "b"]).value == 100.0

    def test_a_lopsided_split_is_not_zero(self):
        """The docstring claimed 0.0 for "extremely imbalanced"; the floor is
        100/max_size because `group_by().len()` never yields an empty group."""
        value = self._balance(["a"] * 99 + ["b"]).value
        assert value == pytest.approx(100 / 99, abs=1e-6)
        assert value > 0.0

    @pytest.mark.parametrize(
        "groups",
        [
            ["a", "a", "b", "b"],
            ["a"] * 99 + ["b"],
            ["a"],
            ["a", "b", "c"],
            ["a"] * 5 + ["b"] * 3 + ["c"],
        ],
    )
    def test_the_score_never_leaves_its_range(self, groups):
        value = self._balance(groups).value
        assert 0.0 < value <= 100.0

    def test_an_empty_frame_has_no_balance(self):
        result = self._balance([])
        assert result.value is None
        assert "undefined" in result.error


class TestTheFourMetricsDisagreeAboutWhatTheirValueMeans:
    """Three read 100 as success; `primary_key_valid` reads 0 as success. Each
    docstring carries the table now."""

    def test_each_docstring_states_its_rule(self):
        import inspect

        from heldtospec.metrics.table_checks import (
            PrimaryKeyValid,
            column_order_check,
            freshness_check,
            partition_balance,
        )

        for obj in (
            column_order_check,
            freshness_check,
            partition_balance,
            PrimaryKeyValid,
        ):
            doc = inspect.getdoc(obj)
            # `` ``min: 100`` `` and `` ``max: 0`` `` both occur, so match the
            # opening of the literal rather than a whole one.
            assert "``min:" in doc or "``max:" in doc, obj

    def test_the_two_conventions_really_do_disagree(self):
        from heldtospec.metrics.table_checks import PrimaryKeyValid, column_order_check

        good_order = column_order_check(
            pl.LazyFrame({"a": [1], "b": [2]}), expected_columns=["a", "b"]
        )
        good_key = PrimaryKeyValid()(pl.LazyFrame({"a": [1, 2]}), key_columns=["a"])
        assert good_order.value == 100.0
        assert good_key.value == 0
