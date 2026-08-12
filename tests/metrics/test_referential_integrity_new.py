"""Unit tests for referential_integrity metric."""

import polars as pl
import pytest

from quivra.metric_result import MetricResult
from quivra.metrics.cross_table import (
    foreign_key_null_rate,
    lookup_coverage,
    orphan_count,
    orphan_rows,
    referential_integrity,
)


def test_referential_integrity_all_valid():
    """Test when all FK values exist in parent."""
    # Parent table
    parent = pl.LazyFrame(
        {"id": [1, 2, 3, 4, 5], "name": ["Alice", "Bob", "Carol", "Dave", "Eve"]}
    )

    # Child table - all FKs valid
    child = pl.LazyFrame({"order_id": [101, 102, 103], "customer_id": [1, 2, 3]})

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 1.0
    assert result.details["orphan_count"] == 0
    assert result.details["total_count"] == 3


def test_referential_integrity_with_orphans():
    """Test when some FK values don't exist in parent."""
    parent = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Carol"]})

    # Child has orphan customer_ids: 99 and 999
    child = pl.LazyFrame(
        {"order_id": [101, 102, 103, 104, 105], "customer_id": [1, 2, 99, 3, 999]}
    )

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0.6  # 3 valid out of 5
    assert result.details["orphan_count"] == 2
    assert result.details["total_count"] == 5
    assert result.details["orphan_percentage"] == 40.0
    assert set(result.details["sample_orphans"]) == {99, 999}


def test_referential_integrity_with_nulls_ignored():
    """Test that null FK values are ignored by default."""
    parent = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Carol"]})

    child = pl.LazyFrame(
        {"order_id": [101, 102, 103, 104], "customer_id": [1, 2, None, 3]}
    )

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
        ignore_nulls=True,
    )

    assert result.value == 1.0  # Only non-null FKs counted
    assert result.details["total_count"] == 3  # Null excluded


def test_referential_integrity_missing_references():
    """Test error handling when references not provided."""
    child = pl.LazyFrame({"order_id": [101], "customer_id": [1]})

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=None,
        parent="customers",
        parent_column="id",
    )

    assert result.value is None
    assert "No references provided" in result.error


def test_referential_integrity_unknown_parent():
    """Test error handling when parent table not in references."""
    parent = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Carol"]})

    child = pl.LazyFrame({"order_id": [101], "customer_id": [1]})

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="unknown_table",  # Wrong parent name
        parent_column="id",
    )

    assert result.value is None
    assert "not found in references" in result.error
    assert "customers" in result.error  # Should show available


def test_referential_integrity_missing_fk_column():
    """Test error handling when FK column doesn't exist."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"order_id": [101, 102]})

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="nonexistent_column",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value is None
    assert "not found in table" in result.error


def test_referential_integrity_missing_parent_column():
    """Test error handling when parent column doesn't exist."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"customer_id": [1, 2]})

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="nonexistent_column",
    )

    assert result.value is None
    assert "not found in parent table" in result.error


def test_referential_integrity_empty_child_table():
    """Test with empty child table."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"customer_id": []}, schema={"customer_id": pl.Int64})

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 1.0  # No orphans in empty table

    assert result.details["total_count"] == 0


def test_referential_integrity_duplicate_fks():
    """Test that duplicate FK values are handled correctly."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})

    # Child has duplicate customer_ids
    child = pl.LazyFrame(
        {
            "order_id": [101, 102, 103, 104, 105],
            "customer_id": [
                1,
                1,
                2,
                99,
                99,
            ],  # Duplicates: 1 appears twice, 99 (orphan) appears twice
        }
    )

    references = {"customers": parent}

    result = referential_integrity(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    # 3 valid (1, 1, 2) out of 5 total
    assert result.value == 0.6
    assert result.details["orphan_count"] == 2  # Two rows with orphan value
    assert result.details["total_count"] == 5


# ===== Tests for orphan_count metric =====


def test_orphan_count_no_orphans():
    """Test orphan_count when all FK values are valid."""
    parent = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Carol"]})
    child = pl.LazyFrame({"order_id": [101, 102, 103], "customer_id": [1, 2, 3]})

    references = {"customers": parent}

    result = orphan_count(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0
    assert result.details["total_count"] == 3
    assert result.details["orphan_percentage"] == 0.0
    assert result.details["sample_orphans"] == []


def test_orphan_count_with_orphans():
    """Test orphan_count when some FK values are invalid."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"customer_id": [1, 1, 2, 99, 999]})

    references = {"customers": parent}

    result = orphan_count(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 2  # 99 and 999
    assert result.details["total_count"] == 5
    assert result.details["orphan_percentage"] == 40.0
    assert set(result.details["sample_orphans"]) == {99, 999}


def test_orphan_count_all_orphans():
    """Test orphan_count when all FK values are invalid."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"customer_id": [99, 100, 101]})

    references = {"customers": parent}

    result = orphan_count(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 3
    assert result.details["total_count"] == 3
    assert result.details["orphan_percentage"] == 100.0


def test_orphan_count_with_nulls():
    """Test orphan_count ignores nulls by default."""
    parent = pl.LazyFrame({"id": [1, 2]})
    child = pl.LazyFrame({"customer_id": [1, 2, None, None]})

    references = {"customers": parent}

    result = orphan_count(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0
    assert result.details["total_count"] == 2  # Nulls excluded


def test_orphan_count_error_missing_column():
    """Test orphan_count with missing FK column."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"order_id": [101, 102]})

    references = {"customers": parent}

    result = orphan_count(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value is None
    assert "not found in table" in result.error


# ===== Tests for orphan_rows metric =====


def test_orphan_rows_with_orphans():
    """Test orphan_rows returns actual row data for orphans."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame(
        {
            "order_id": [101, 102, 103, 104, 105],
            "customer_id": [1, 2, 99, 999, 1],
            "amount": [100.0, 200.0, 150.0, 300.0, 50.0],
        }
    )

    references = {"customers": parent}

    result = orphan_rows(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
        sample_size=10,
    )

    assert result.value == 2  # 2 orphan rows
    assert result.details["orphan_count"] == 2
    assert result.details["sample_size"] == 2
    assert len(result.details["sample_rows"]) == 2

    # Check that we got actual row data
    sample_rows = result.details["sample_rows"]
    orphan_customer_ids = [row["customer_id"] for row in sample_rows]
    assert set(orphan_customer_ids) == {99, 999}

    # Verify all columns are present
    assert "order_id" in sample_rows[0]
    assert "amount" in sample_rows[0]


def test_orphan_rows_no_orphans():
    """Test orphan_rows when there are no orphans."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"order_id": [101, 102, 103], "customer_id": [1, 2, 3]})

    references = {"customers": parent}

    result = orphan_rows(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0
    assert result.details["orphan_count"] == 0
    assert result.details["sample_size"] == 0
    assert result.details["sample_rows"] == []


def test_orphan_rows_custom_sample_size():
    """Test orphan_rows respects sample_size parameter."""
    parent = pl.LazyFrame({"id": [1, 2]})
    child = pl.LazyFrame(
        {
            "order_id": [101, 102, 103, 104, 105],
            "customer_id": [99, 100, 101, 102, 103],  # All orphans
        }
    )

    references = {"customers": parent}

    result = orphan_rows(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
        sample_size=3,  # Request only 3 samples
    )

    assert result.value == 5  # Total orphan count
    assert result.details["orphan_count"] == 5
    assert result.details["sample_size"] == 3  # But only 3 samples returned
    assert len(result.details["sample_rows"]) == 3


def test_orphan_rows_error_missing_column():
    """Test orphan_rows with missing FK column."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"order_id": [101, 102]})

    references = {"customers": parent}

    result = orphan_rows(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value is None
    assert "not found in table" in result.error


# ===== Tests for lookup_coverage metric =====


def test_lookup_coverage_full_coverage():
    """Test lookup_coverage when all parent values are used by child."""
    parent = pl.LazyFrame({"id": [1, 2, 3], "name": ["Alice", "Bob", "Carol"]})
    child = pl.LazyFrame(
        {"order_id": [101, 102, 103, 104], "customer_id": [1, 2, 3, 1]}
    )  # All parent IDs used

    references = {"customers": parent}

    result = lookup_coverage(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 1.0  # 100% coverage
    assert result.details["used_count"] == 3
    assert result.details["total_parent_count"] == 3
    assert result.details["unused_count"] == 0
    assert result.details["coverage_percentage"] == 100.0
    assert result.details["sample_unused"] == []


def test_lookup_coverage_partial_coverage():
    """Test lookup_coverage when some parent values are unused."""
    parent = pl.LazyFrame(
        {"id": [1, 2, 3, 4, 5], "name": ["Alice", "Bob", "Carol", "Dave", "Eve"]}
    )
    child = pl.LazyFrame(
        {"order_id": [101, 102, 103], "customer_id": [1, 2, 1]}
    )  # Only IDs 1,2 used

    references = {"customers": parent}

    result = lookup_coverage(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0.4  # 2 out of 5 = 40%
    assert result.details["used_count"] == 2
    assert result.details["total_parent_count"] == 5
    assert result.details["unused_count"] == 3
    assert result.details["coverage_percentage"] == 40.0
    assert set(result.details["sample_unused"]) == {3, 4, 5}


def test_lookup_coverage_no_coverage():
    """Test lookup_coverage when no parent values are used."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame(
        {"order_id": [101, 102], "customer_id": [99, 100]}
    )  # No valid IDs

    references = {"customers": parent}

    result = lookup_coverage(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0.0  # 0% coverage
    assert result.details["used_count"] == 0
    assert result.details["unused_count"] == 3
    assert result.details["coverage_percentage"] == 0.0
    assert set(result.details["sample_unused"]) == {1, 2, 3}


def test_lookup_coverage_with_nulls():
    """Test lookup_coverage ignores nulls by default."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame(
        {"customer_id": [1, 2, None, None]}
    )  # Nulls shouldn't affect coverage

    references = {"customers": parent}

    result = lookup_coverage(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert (
        result.value == 0.666666666 or abs(result.value - 0.6666666666666666) < 0.01
    )  # 2 out of 3
    assert result.details["used_count"] == 2
    assert result.details["total_parent_count"] == 3
    assert result.details["unused_count"] == 1


def test_lookup_coverage_error_missing_column():
    """Test lookup_coverage with missing FK column."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"order_id": [101, 102]})

    references = {"customers": parent}

    result = lookup_coverage(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value is None
    assert "not found in table" in result.error


def test_lookup_coverage_empty_child():
    """Test lookup_coverage with empty child table."""
    parent = pl.LazyFrame({"id": [1, 2, 3]})
    child = pl.LazyFrame({"customer_id": []}, schema={"customer_id": pl.Int64})

    references = {"customers": parent}

    result = lookup_coverage(
        df=child,
        column="customer_id",
        references=references,
        parent="customers",
        parent_column="id",
    )

    assert result.value == 0.0  # No parent values used
    assert result.details["used_count"] == 0
    assert result.details["total_parent_count"] == 3


# ===== Tests for foreign_key_null_rate metric =====


def test_foreign_key_null_rate_no_nulls():
    """Test foreign_key_null_rate when no nulls exist."""
    df = pl.LazyFrame({"customer_id": [1, 2, 3, 4, 5]})

    result = foreign_key_null_rate(df=df, column="customer_id")

    assert result.value == 0.0
    assert result.details["null_count"] == 0
    assert result.details["total_count"] == 5
    assert result.details["null_percentage"] == 0.0


def test_foreign_key_null_rate_some_nulls():
    """Test foreign_key_null_rate with partial nulls."""
    df = pl.LazyFrame({"customer_id": [1, 2, None, 4, None]})

    result = foreign_key_null_rate(df=df, column="customer_id")

    assert result.value == 0.4  # 2 out of 5 = 40%
    assert result.details["null_count"] == 2
    assert result.details["total_count"] == 5
    assert result.details["null_percentage"] == 40.0


def test_foreign_key_null_rate_all_nulls():
    """Test foreign_key_null_rate when all values are null."""
    df = pl.LazyFrame({"customer_id": [None, None, None]})

    result = foreign_key_null_rate(df=df, column="customer_id")

    assert result.value == 1.0  # 100% null
    assert result.details["null_count"] == 3
    assert result.details["total_count"] == 3
    assert result.details["null_percentage"] == 100.0


def test_foreign_key_null_rate_empty_table():
    """Test foreign_key_null_rate with empty table."""
    df = pl.LazyFrame({"customer_id": []}, schema={"customer_id": pl.Int64})

    result = foreign_key_null_rate(df=df, column="customer_id")

    assert result.value == 0.0  # No rows = 0% null
    assert result.details["null_count"] == 0
    assert result.details["total_count"] == 0


def test_foreign_key_null_rate_missing_column():
    """Test foreign_key_null_rate with missing column."""
    df = pl.LazyFrame({"order_id": [1, 2, 3]})

    result = foreign_key_null_rate(df=df, column="customer_id")

    assert result.value is None
    assert "not found in table" in result.error
