import polars as pl
import pytest

from quivra.infer.patterns import detect_common_pattern


def test_detect_uuid():
    data = pl.Series(
        "uuids",
        [
            "123e4567-e89b-12d3-a456-426614174000",
            "c4a760a8-dbcf-5254-a0d9-6a4474bd1b62",
            None,
        ],
    )
    pattern = detect_common_pattern(data)
    assert pattern is not None
    assert "0-9a-fA-F" in pattern


def test_detect_email():
    data = pl.Series("emails", ["user@example.com", "admin@org.org", None])
    pattern = detect_common_pattern(data)
    assert pattern == r"^[\w\.-]+@[\w\.-]+\.\w+$"


def test_detect_date():
    data = pl.Series(
        "dates",
        [
            "2023-01-01",
            "2023-12-31",
        ],
    )
    pattern = detect_common_pattern(data)
    assert pattern == r"^\d{4}-\d{2}-\d{2}$"


def test_no_pattern():
    data = pl.Series(
        "random",
        [
            "abc",
            "123",
            "!!!",
        ],
    )
    pattern = detect_common_pattern(data)
    assert pattern is None


def test_mixed_dirty_data():
    # Only 50% match, should return None (threshold is 99.9%)
    data = pl.Series(
        "mixed",
        [
            "user@example.com",
            "NOT_AN_EMAIL",
        ],
    )
    pattern = detect_common_pattern(data)
    assert pattern is None
