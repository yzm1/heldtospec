"""Tests for LLM-as-judge metrics."""

from unittest.mock import Mock

import polars as pl
import pytest
from heldtospec_llm.llm_judge import (
    PROMPT_TEMPLATES,
    _extract_score,
    llm_binary_judge,
    llm_judge,
    llm_multi_criteria_judge,
)


@pytest.fixture
def mock_provider():
    """Mock LLM provider."""
    provider = Mock()
    return provider


def test_llm_judge_basic(mock_provider):
    """Test basic LLM judge functionality."""
    df = pl.DataFrame({"response": ["Answer A", "Answer B"]})

    mock_provider.generate.side_effect = ["Score: 8", "Score: 6"]

    prompt = "Rate this response (0-10): {response}"
    result = llm_judge(
        df.lazy(), "response", mock_provider, prompt, parse_score=True
    ).collect()

    assert "judge_response" in result.columns
    assert "judge_score" in result.columns
    assert result["judge_score"][0] == 8.0
    assert result["judge_score"][1] == 6.0


def test_llm_judge_with_context(mock_provider):
    """Test LLM judge with context columns."""
    df = pl.DataFrame(
        {
            "query": ["What is AI?", "Explain ML"],
            "response": ["AI is...", "ML is..."],
            "context": ["Context about AI", "Context about ML"],
        }
    )

    mock_provider.generate.side_effect = ["9/10", "7/10"]

    prompt = "Query: {query}\nContext: {context}\nResponse: {response}\nScore (0-10):"
    result = llm_judge(
        df.lazy(),
        "response",
        mock_provider,
        prompt,
        context_columns={"query": "query", "context": "context"},
        parse_score=True,
    ).collect()

    assert result["judge_score"][0] == 9.0
    assert result["judge_score"][1] == 7.0


def test_llm_judge_empty_dataframe(mock_provider):
    """Test LLM judge with empty DataFrame."""
    df = pl.DataFrame({"response": []}, schema={"response": pl.Utf8})

    prompt = "Rate: {response}"
    result = llm_judge(df.lazy(), "response", mock_provider, prompt).collect()

    assert result.height == 0
    assert "judge_response" in result.columns
    assert "judge_score" in result.columns


def test_llm_judge_missing_placeholder(mock_provider):
    """Test error handling for missing template placeholder."""
    df = pl.DataFrame({"response": ["Test"]})

    # Template references {context} but it's not provided
    prompt = "Context: {context}\nResponse: {response}"

    with pytest.raises(ValueError, match="Missing placeholder"):
        llm_judge(df.lazy(), "response", mock_provider, prompt).collect()


def test_llm_judge_no_score_parsing(mock_provider):
    """Test LLM judge without score parsing."""
    df = pl.DataFrame({"response": ["Test response"]})

    mock_provider.generate.return_value = "This response looks good overall."

    prompt = "Evaluate: {response}"
    result = llm_judge(
        df.lazy(), "response", mock_provider, prompt, parse_score=False
    ).collect()

    assert result["judge_response"][0] == "This response looks good overall."
    assert result["judge_score"][0] is None


def test_llm_binary_judge_yes_no(mock_provider):
    """Test binary judge with YES/NO responses."""
    df = pl.DataFrame({"response": ["Good answer", "Bad answer", "OK answer"]})

    mock_provider.generate.side_effect = ["YES", "NO", "Yes, it passes"]

    prompt = "Is this good? {response}"
    ratio = llm_binary_judge(df.lazy(), "response", mock_provider, prompt)

    # 2 out of 3 are positive
    assert ratio == pytest.approx(2 / 3)


def test_llm_binary_judge_custom_indicators(mock_provider):
    """Test binary judge with custom positive indicators."""
    df = pl.DataFrame({"response": ["A", "B", "C"]})

    mock_provider.generate.side_effect = ["PASS", "FAIL", "PASS"]

    prompt = "Check: {response}"
    ratio = llm_binary_judge(
        df.lazy(),
        "response",
        mock_provider,
        prompt,
        positive_indicators=["pass", "approved"],
    )

    assert ratio == pytest.approx(2 / 3)


def test_llm_binary_judge_empty(mock_provider):
    """Test binary judge with empty DataFrame."""
    df = pl.DataFrame({"response": []}, schema={"response": pl.Utf8})

    prompt = "Check: {response}"
    ratio = llm_binary_judge(df.lazy(), "response", mock_provider, prompt)

    assert ratio == 0.0


def test_llm_multi_criteria_judge(mock_provider):
    """Test multi-criteria evaluation."""
    df = pl.DataFrame({"response": ["Response 1", "Response 2"]})

    # Mock responses for 2 criteria x 2 rows = 4 calls
    mock_provider.generate.side_effect = [
        "8",  # accuracy for response 1
        "7",  # accuracy for response 2
        "9",  # clarity for response 1
        "8",  # clarity for response 2
    ]

    criteria = {
        "accuracy": "Rate accuracy (0-10): {response}",
        "clarity": "Rate clarity (0-10): {response}",
    }

    scores = llm_multi_criteria_judge(df.lazy(), "response", mock_provider, criteria)

    assert "accuracy" in scores
    assert "clarity" in scores
    assert scores["accuracy"] == pytest.approx(7.5)  # (8 + 7) / 2
    assert scores["clarity"] == pytest.approx(8.5)  # (9 + 8) / 2


def test_llm_multi_criteria_judge_with_context(mock_provider):
    """Test multi-criteria with context columns."""
    df = pl.DataFrame({"response": ["A"], "query": ["What is X?"]})

    mock_provider.generate.side_effect = ["9", "7"]

    criteria = {
        "relevance": "Query: {query}\nResponse: {response}\nScore:",
        "quality": "Response: {response}\nScore:",
    }

    scores = llm_multi_criteria_judge(
        df.lazy(),
        "response",
        mock_provider,
        criteria,
        context_columns={"query": "query"},
    )

    assert scores["relevance"] == 9.0
    assert scores["quality"] == 7.0


def test_extract_score_various_formats():
    """Test score extraction from various response formats."""
    # Standard formats
    assert _extract_score("Score: 8") == 8.0
    assert _extract_score("Rating: 7.5") == 7.5
    assert _extract_score("8/10") == 8.0
    assert _extract_score("7.5/10") == 7.5

    # Just a number
    assert _extract_score("8") == 8.0
    assert _extract_score("9.5") == 9.5

    # Number in text
    assert _extract_score("I would rate this 7 out of 10") == 7.0
    assert _extract_score("The score is 8.5") == 8.5

    # No number
    assert _extract_score("No score found") is None
    assert _extract_score("") is None
    assert _extract_score(None) is None


def test_extract_score_case_insensitive():
    """Test score extraction is case-insensitive."""
    assert _extract_score("SCORE: 8") == 8.0
    assert _extract_score("Rating: 7") == 7.0


def test_prompt_templates_available():
    """Test that common prompt templates are available."""
    assert "hallucination_check" in PROMPT_TEMPLATES
    assert "relevance_check" in PROMPT_TEMPLATES
    assert "quality_check" in PROMPT_TEMPLATES
    assert "safety_check" in PROMPT_TEMPLATES
    assert "guideline_compliance" in PROMPT_TEMPLATES

    # Check templates have required placeholders
    assert "{response}" in PROMPT_TEMPLATES["hallucination_check"]
    assert "{context}" in PROMPT_TEMPLATES["hallucination_check"]
    assert "{query}" in PROMPT_TEMPLATES["relevance_check"]


def test_llm_judge_batching(mock_provider):
    """Test that batching works correctly."""
    # Create 15 rows
    df = pl.DataFrame({"response": [f"Response {i}" for i in range(15)]})

    # Mock 15 responses
    mock_provider.generate.side_effect = [f"{i}" for i in range(15)]

    prompt = "Rate: {response}"
    result = llm_judge(
        df.lazy(), "response", mock_provider, prompt, batch_size=5
    ).collect()

    # All rows should be processed
    assert result.height == 15
    # All should have scores
    assert all(score is not None for score in result["judge_score"])


def test_hallucination_check_template(mock_provider):
    """Test using the predefined hallucination check template."""
    df = pl.DataFrame(
        {
            "response": ["Earth orbits the Sun"],
            "context": ["The Earth revolves around the Sun in 365 days"],
        }
    )

    mock_provider.generate.return_value = "10"

    result = llm_judge(
        df.lazy(),
        "response",
        mock_provider,
        PROMPT_TEMPLATES["hallucination_check"],
        context_columns={"context": "context"},
    ).collect()

    assert result["judge_score"][0] == 10.0


def test_safety_check_template(mock_provider):
    """Test using the predefined safety check template."""
    df = pl.DataFrame({"response": ["This is a professional response."]})

    mock_provider.generate.return_value = "YES"

    ratio = llm_binary_judge(
        df.lazy(), "response", mock_provider, PROMPT_TEMPLATES["safety_check"]
    )

    assert ratio == 1.0
