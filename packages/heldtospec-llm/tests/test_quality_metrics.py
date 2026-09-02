"""Tests for quality metrics."""

import polars as pl
import pytest
from heldtospec_llm.quality_metrics import (
    json_validity,
    response_completeness,
    response_length,
)


def test_response_length_characters():
    """Test character counting."""
    df = pl.DataFrame({"response": ["Hello", "World", "Test"]})

    length = response_length(df.lazy(), "response", unit="characters")
    assert length == 5 + 5 + 4  # Sum of lengths


def test_response_completeness():
    """Test completeness checking."""
    df = pl.DataFrame(
        {
            "response": [
                "This is a complete response",  # 27 chars - complete
                "Short",  # 5 chars - incomplete
                "Another complete one",  # 20 chars - complete
            ]
        }
    )

    ratio = response_completeness(df.lazy(), "response", min_length=10)
    assert ratio == pytest.approx(2 / 3)  # 2 out of 3 are complete


def test_json_validity():
    """Test JSON validation."""
    df = pl.DataFrame(
        {
            "response": [
                '{"name": "Alice", "age": 30}',  # Valid
                '{"name": "Bob", "age": 25',  # Invalid (missing })
                '{"valid": true}',  # Valid
            ]
        }
    )

    ratio = json_validity(df.lazy(), "response")
    assert ratio == pytest.approx(2 / 3)  # 2 out of 3 are valid


def test_response_length_empty():
    """Test with empty DataFrame."""
    df = pl.DataFrame({"response": []}, schema={"response": pl.Utf8})

    length = response_length(df.lazy(), "response", unit="characters")
    assert length == 0


def test_response_completeness_empty():
    """Test completeness with empty DataFrame."""
    df = pl.DataFrame({"response": []}, schema={"response": pl.Utf8})

    ratio = response_completeness(df.lazy(), "response")
    assert ratio == 0.0


def test_json_validity_empty():
    """Test JSON validity with empty DataFrame."""
    df = pl.DataFrame({"response": []})

    ratio = json_validity(df.lazy(), "response")
    assert ratio == 0.0
