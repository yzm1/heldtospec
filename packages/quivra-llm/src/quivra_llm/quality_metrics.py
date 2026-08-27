"""Response quality metrics for LLM outputs."""

import polars as pl


def response_length(
    df: pl.LazyFrame,
    column: str,
    unit: str = "characters",
) -> int:
    """Measure response length in characters or tokens.

    Args:
        df: DataFrame with LLM responses
        column: Column containing responses
        unit: "characters" or "tokens"

    Returns:
        Total length
    """
    if unit == "characters":
        result = df.select(pl.col(column).str.len_chars().sum()).collect().item()
        return result or 0
    elif unit == "tokens":
        # Token counting requires tiktoken - implement in metrics registration
        raise NotImplementedError("Token counting requires provider integration")
    else:
        raise ValueError(f"Unknown unit: {unit}. Use 'characters' or 'tokens'")


def response_completeness(
    df: pl.LazyFrame,
    column: str,
    min_length: int = 10,
) -> float:
    """Check for truncated or incomplete responses.

    Args:
        df: DataFrame with LLM responses
        column: Column containing responses
        min_length: Minimum character length for complete response

    Returns:
        Ratio of complete responses (0.0-1.0)
    """
    result = df.select(
        [
            pl.len().alias("total"),
            (pl.col(column).str.len_chars() >= min_length).sum().alias("complete"),
        ]
    ).collect()

    total = result["total"][0]
    if total == 0:
        return 0.0
    complete = result["complete"][0]

    return float(complete / total)


def json_validity(
    df: pl.LazyFrame,
    column: str,
) -> float:
    """Check if responses are valid JSON.

    Args:
        df: DataFrame with LLM responses
        column: Column containing JSON responses

    Returns:
        Ratio of valid JSON responses (0.0-1.0)
    """
    import json

    def is_valid_json(text: str) -> bool:
        try:
            json.loads(text)
            return True
        except (json.JSONDecodeError, TypeError):
            return False

    result = df.select(
        [
            pl.len().alias("total"),
            pl.col(column)
            .map_elements(is_valid_json, return_dtype=pl.Boolean)
            .sum()
            .alias("valid"),
        ]
    ).collect()

    total = result["total"][0]
    valid = result["valid"][0]

    return valid / total if total > 0 else 0.0
