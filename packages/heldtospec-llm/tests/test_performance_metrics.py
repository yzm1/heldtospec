"""Tests for performance metrics."""

import polars as pl
import pytest
from heldtospec_llm.performance_metrics import (
    cost_estimate,
    latency_check,
    token_count,
)


def test_latency_check():
    """Test latency statistics."""
    df = pl.DataFrame({"latency_ms": [100, 200, 150, 300, 250]})

    stats = latency_check(df.lazy(), "latency_ms")

    assert stats["min_ms"] == 100
    assert stats["max_ms"] == 300
    assert stats["mean_ms"] == 200
    assert stats["p50_ms"] == 200  # median


def test_token_count():
    """Test token counting."""
    df = pl.DataFrame({"input_tokens": [100, 150, 200], "output_tokens": [50, 75, 100]})

    counts = token_count(df.lazy(), "input_tokens", "output_tokens")

    assert counts["total_input_tokens"] == 450
    assert counts["total_output_tokens"] == 225
    assert counts["total_tokens"] == 675


def test_cost_estimate():
    """Test cost estimation."""
    df = pl.DataFrame({"input_tokens": [1000, 2000], "output_tokens": [500, 1000]})

    cost = cost_estimate(
        df.lazy(),
        "input_tokens",
        "output_tokens",
        input_cost_per_1k=0.03,
        output_cost_per_1k=0.06,
    )

    # (3000 input * 0.03 / 1000) + (1500 output * 0.06 / 1000)
    # = 0.09 + 0.09 = 0.18
    assert cost == pytest.approx(0.18)


def test_latency_check_empty():
    """Test latency with empty DataFrame."""
    df = pl.DataFrame({"latency_ms": []}, schema={"latency_ms": pl.Float64})

    stats = latency_check(df.lazy(), "latency_ms")

    # All values should be 0 for empty data
    assert stats["min_ms"] == 0
    assert stats["max_ms"] == 0
    assert stats["mean_ms"] == 0
    assert stats["p50_ms"] == 0
    assert stats["p95_ms"] == 0
    assert stats["p99_ms"] == 0


def test_token_count_empty():
    """Test token count with empty DataFrame."""
    df = pl.DataFrame(
        {"input_tokens": [], "output_tokens": []},
        schema={"input_tokens": pl.Int64, "output_tokens": pl.Int64},
    )

    counts = token_count(df.lazy(), "input_tokens", "output_tokens")

    assert counts["total_input_tokens"] == 0
    assert counts["total_output_tokens"] == 0
    assert counts["total_tokens"] == 0
