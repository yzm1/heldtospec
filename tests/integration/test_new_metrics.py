# tests/integration/test_new_metrics.py

import polars as pl
import pytest

from heldtospec.metric_result import MetricResult
from heldtospec.metrics.basic_stats import ColumnPercentile
from heldtospec.metrics.completeness import DuplicateRowCount
from heldtospec.metrics.validity_checks import (
    enum_check,
    range_check,
    regex_match,
    type_mismatch_check,
    unique_key_check,
)


@pytest.fixture
def sample_data_lf():
    return pl.LazyFrame(
        {
            "id": [1, 2, 3, 4, 5],
            "score": [10.0, 20.0, 30.0, 40.0, 50.0],
            "category": ["A", "B", "A", "C", "B"],
            "email": [
                "user1@example.com",
                "user2@example.com",
                "invalid-email",
                "user4@example.com",
                None,
            ],
            "mixed_type": ["123", "abc", "45.6", "def", "789"],
        }
    )


def test_column_percentile(sample_data_lf):
    """Test column_percentile metric."""
    metric = ColumnPercentile()
    # 50th percentile (median) of [10, 20, 30, 40, 50] is 30
    result = metric(sample_data_lf.select("score"), p=50)
    assert isinstance(result, MetricResult)
    assert result.value == 30.0

    # 90th percentile
    result_90 = metric(sample_data_lf.select("score"), p=90)
    assert result_90.value == 46.0  # Linear interpolation: 40 + 0.6*(50-40) = 46


def test_regex_match(sample_data_lf):
    """Test regex_match metric."""
    # Pattern for email: something@something.something
    pattern = r"^[\w\.-]+@[\w\.-]+\.\w+$"

    # 4 non-null values: 3 valid emails, 1 invalid ("invalid-email")
    # 3/4 = 75%
    result = regex_match(sample_data_lf.select("email"), pattern=pattern)
    assert isinstance(result, MetricResult)
    assert result.value == 75.0


def test_range_check(sample_data_lf):
    """Test range_check metric."""
    # Range [15, 45]
    # Values: 10 (out), 20 (in), 30 (in), 40 (in), 50 (out)
    # 3/5 = 60%
    result = range_check(sample_data_lf.select("score"), min=15.0, max=45.0)
    assert isinstance(result, MetricResult)
    assert result.value == 60.0


def test_enum_check(sample_data_lf):
    """Test enum_check metric."""
    # Allowed: A, B
    # Values: A, B, A, C, B
    # 4/5 = 80%
    result = enum_check(sample_data_lf.select("category"), allowed=["A", "B"])
    assert isinstance(result, MetricResult)
    assert result.value == 80.0


def test_unique_key_check(sample_data_lf):
    """Test unique_key_check metric."""
    # ID column is unique
    result = unique_key_check(sample_data_lf, columns=["id"])
    assert isinstance(result, MetricResult)
    assert result.value == 100.0

    # Category column is not unique (A, B repeated)
    # Unique: A, B, C (3)
    # Total: 5
    # 3/5 = 60%
    result_cat = unique_key_check(sample_data_lf, columns=["category"])
    assert result_cat.value == 60.0


def test_duplicate_row_count():
    """Test DuplicateRowCount metric."""
    df = pl.LazyFrame(
        {
            "col1": [1, 1, 2, 3, 3, 3],
            "col2": ["a", "a", "b", "c", "c", "c"],
        }
    )
    # Duplicates:
    # (1, a) appears twice -> 1 duplicate
    # (3, c) appears thrice -> 2 duplicates
    # Total duplicates = 3

    metric = DuplicateRowCount()
    result = metric(df)
    assert isinstance(result, MetricResult)
    assert result.value == 3


def test_type_mismatch_check(sample_data_lf):
    """Test type_mismatch_check metric."""
    # mixed_type column: ["123", "abc", "45.6", "def", "789"]
    # Numeric looking: "123", "45.6", "789" (3)
    # Total: 5
    # 3/5 = 60%
    result = type_mismatch_check(sample_data_lf.select("mixed_type"))
    assert isinstance(result, MetricResult)
    assert result.value == 60.0
