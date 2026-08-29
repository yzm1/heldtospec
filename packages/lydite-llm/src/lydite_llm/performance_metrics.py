"""Performance tracking metrics for LLM operations."""

import polars as pl


def latency_check(
    df: pl.LazyFrame,
    column: str,
) -> dict:
    """Measure response latency statistics.

    Args:
        df: DataFrame with latency values
        column: Column containing latency in milliseconds

    Returns:
        Dict with min, max, mean, p50, p95, p99 latencies
    """
    result = df.select(
        [
            pl.col(column).min().alias("min"),
            pl.col(column).max().alias("max"),
            pl.col(column).mean().alias("mean"),
            pl.col(column).median().alias("p50"),
            pl.col(column).quantile(0.95).alias("p95"),
            pl.col(column).quantile(0.99).alias("p99"),
        ]
    ).collect()

    return {
        "min_ms": result["min"][0] or 0,
        "max_ms": result["max"][0] or 0,
        "mean_ms": result["mean"][0] or 0,
        "p50_ms": result["p50"][0] or 0,
        "p95_ms": result["p95"][0] or 0,
        "p99_ms": result["p99"][0] or 0,
    }


def token_count(
    df: pl.LazyFrame,
    input_column: str,
    output_column: str,
) -> dict:
    """Count total tokens used (input + output).

    Args:
        df: DataFrame with token counts
        input_column: Column containing input token counts
        output_column: Column containing output token counts

    Returns:
        Dict with total_input, total_output, total_tokens
    """
    result = df.select(
        [
            pl.col(input_column).sum().alias("input_tokens"),
            pl.col(output_column).sum().alias("output_tokens"),
        ]
    ).collect()

    input_tokens = result["input_tokens"][0] or 0
    output_tokens = result["output_tokens"][0] or 0

    return {
        "total_input_tokens": input_tokens,
        "total_output_tokens": output_tokens,
        "total_tokens": input_tokens + output_tokens,
    }


def cost_estimate(
    df: pl.LazyFrame,
    input_column: str,
    output_column: str,
    input_cost_per_1k: float = 0.03,
    output_cost_per_1k: float = 0.06,
) -> float:
    """Estimate API cost based on token usage.

    Args:
        df: DataFrame with token counts
        input_column: Column containing input token counts
        output_column: Column containing output token counts
        input_cost_per_1k: Cost per 1000 input tokens (default: GPT-4)
        output_cost_per_1k: Cost per 1000 output tokens (default: GPT-4)

    Returns:
        Estimated cost in USD
    """
    counts = token_count(df, input_column, output_column)

    input_cost = (counts["total_input_tokens"] / 1000) * input_cost_per_1k
    output_cost = (counts["total_output_tokens"] / 1000) * output_cost_per_1k

    return float(input_cost + output_cost)
