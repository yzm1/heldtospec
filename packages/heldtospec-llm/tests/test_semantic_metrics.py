"""Tests for semantic similarity metrics."""

from unittest.mock import Mock, patch

import numpy as np
import polars as pl
import pytest
from heldtospec_llm.semantic_metrics import (
    embedding_drift,
    response_relevance,
    semantic_consistency,
)


@pytest.fixture
def mock_embedding_model():
    """Mock EmbeddingModel for testing without heavy dependencies."""
    with patch("heldtospec_llm.semantic_metrics.EmbeddingModel") as mock_class:
        mock_instance = Mock()
        mock_class.return_value = mock_instance
        yield mock_instance


def test_response_relevance(mock_embedding_model):
    """Test response relevance metric."""
    df = pl.DataFrame(
        {
            "query": ["What is Python?", "Explain machine learning"],
            "response": [
                "Python is a programming language",
                "ML is a subset of AI",
            ],
        }
    )

    # Mock embeddings: high similarity
    query_embeddings = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    response_embeddings = np.array([[0.9, 0.1, 0.0], [0.1, 0.9, 0.0]])

    mock_embedding_model.encode.side_effect = [query_embeddings, response_embeddings]

    relevance = response_relevance(df.lazy(), "query", "response")

    # Should be high relevance (close to 1.0)
    assert relevance > 0.8
    assert relevance <= 1.0


def test_response_relevance_empty(mock_embedding_model):
    """Test response relevance with empty DataFrame."""
    df = pl.DataFrame(
        {"query": [], "response": []}, schema={"query": pl.Utf8, "response": pl.Utf8}
    )

    relevance = response_relevance(df.lazy(), "query", "response")

    assert relevance == 0.0


def test_response_relevance_with_nulls(mock_embedding_model):
    """Test response relevance with null values."""
    df = pl.DataFrame({"query": ["What is AI?", None], "response": ["AI is...", None]})

    # Mock embeddings for 2 pairs (nulls converted to empty strings)
    mock_embedding_model.encode.side_effect = [
        np.array([[1.0, 0.0], [0.0, 0.0]]),  # queries
        np.array([[0.9, 0.1], [0.0, 0.0]]),  # responses
    ]

    relevance = response_relevance(df.lazy(), "query", "response")

    # Should handle nulls gracefully
    assert 0.0 <= relevance <= 1.0


def test_semantic_consistency(mock_embedding_model):
    """Test semantic consistency metric."""
    df = pl.DataFrame(
        {
            "group": ["q1", "q1", "q1", "q2", "q2"],
            "response": [
                "Answer A1",
                "Answer A2",  # Similar to A1
                "Answer A3",  # Similar to A1
                "Answer B1",
                "Answer B2",  # Similar to B1
            ],
        }
    )

    # Mock embeddings: q1 group is consistent, q2 group is consistent
    mock_embedding_model.encode.side_effect = [
        # First group (q1): all similar
        np.array([[1.0, 0.0], [0.95, 0.05], [0.9, 0.1]]),
        # Second group (q2): all similar
        np.array([[0.0, 1.0], [0.05, 0.95]]),
    ]

    consistency = semantic_consistency(df.lazy(), "response", "group", threshold=0.8)

    # Both groups should be consistent
    assert consistency == 1.0


def test_semantic_consistency_inconsistent_group(mock_embedding_model):
    """Test semantic consistency with inconsistent responses."""
    df = pl.DataFrame(
        {
            "group": ["q1", "q1", "q1"],
            "response": ["Answer A", "Answer B", "Completely different"],
        }
    )

    # Mock embeddings: last response is very different
    mock_embedding_model.encode.side_effect = [
        np.array([[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]])  # Last one is orthogonal
    ]

    consistency = semantic_consistency(df.lazy(), "response", "group", threshold=0.8)

    # Group should be inconsistent
    assert consistency == 0.0


def test_semantic_consistency_empty(mock_embedding_model):
    """Test semantic consistency with empty DataFrame."""
    df = pl.DataFrame(
        {"group": [], "response": []}, schema={"group": pl.Utf8, "response": pl.Utf8}
    )

    consistency = semantic_consistency(df.lazy(), "response", "group")

    assert consistency == 0.0


def test_semantic_consistency_single_response_per_group(mock_embedding_model):
    """Test semantic consistency when each group has only one response."""
    df = pl.DataFrame({"group": ["q1", "q2", "q3"], "response": ["A1", "A2", "A3"]})

    # Should skip groups with <2 responses
    consistency = semantic_consistency(df.lazy(), "response", "group")

    # No groups have enough responses to measure
    assert consistency == 0.0


def test_embedding_drift(mock_embedding_model):
    """Test embedding drift detection."""
    current_df = pl.DataFrame(
        {"response": ["Current response 1", "Current response 2"]}
    )
    baseline_df = pl.DataFrame(
        {"response": ["Baseline response 1", "Baseline response 2"]}
    )

    # Mock embeddings: similar centroids, similar variance
    current_embeddings = np.array([[1.0, 0.0], [0.9, 0.1]])
    baseline_embeddings = np.array([[1.0, 0.1], [0.9, 0.0]])

    mock_embedding_model.encode.side_effect = [current_embeddings, baseline_embeddings]

    drift = embedding_drift(current_df.lazy(), baseline_df.lazy(), "response")

    assert "centroid_distance" in drift
    assert "variance_ratio" in drift
    # Allow small negative values due to floating point precision
    assert -0.001 <= drift["centroid_distance"] <= 2.0
    assert drift["variance_ratio"] >= 0.0


def test_embedding_drift_large_drift(mock_embedding_model):
    """Test embedding drift with significant drift."""
    current_df = pl.DataFrame({"response": ["Response A", "Response B"]})
    baseline_df = pl.DataFrame({"response": ["Response X", "Response Y"]})

    # Mock embeddings: very different centroids
    current_embeddings = np.array([[1.0, 0.0], [0.9, 0.1]])
    baseline_embeddings = np.array([[0.0, 1.0], [0.1, 0.9]])  # Orthogonal

    mock_embedding_model.encode.side_effect = [current_embeddings, baseline_embeddings]

    drift = embedding_drift(current_df.lazy(), baseline_df.lazy(), "response")

    # Should detect significant drift
    assert drift["centroid_distance"] > 0.5


def test_embedding_drift_empty(mock_embedding_model):
    """Test embedding drift with empty DataFrames."""
    current_df = pl.DataFrame({"response": []}, schema={"response": pl.Utf8})
    baseline_df = pl.DataFrame({"response": []}, schema={"response": pl.Utf8})

    drift = embedding_drift(current_df.lazy(), baseline_df.lazy(), "response")

    assert drift["centroid_distance"] == 0.0
    assert drift["variance_ratio"] == 1.0


def test_embedding_drift_with_nulls(mock_embedding_model):
    """Test embedding drift with null values."""
    current_df = pl.DataFrame({"response": ["Response", None]})
    baseline_df = pl.DataFrame({"response": ["Baseline", None]})

    # Mock embeddings (nulls converted to empty strings)
    mock_embedding_model.encode.side_effect = [
        np.array([[1.0, 0.0], [0.0, 0.0]]),
        np.array([[0.9, 0.1], [0.0, 0.0]]),
    ]

    drift = embedding_drift(current_df.lazy(), baseline_df.lazy(), "response")

    # Should handle nulls gracefully
    assert 0.0 <= drift["centroid_distance"] <= 2.0
    assert drift["variance_ratio"] >= 0.0
