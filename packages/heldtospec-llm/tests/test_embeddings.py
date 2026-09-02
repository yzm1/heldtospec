"""Tests for embedding utilities."""

import sys
import types

import numpy as np
import pytest
from heldtospec_llm.embeddings import (
    EmbeddingModel,
    compute_centroid,
    cosine_similarity,
    embedding_variance,
    pairwise_cosine_similarity,
)


@pytest.fixture
def sample_vectors():
    """Sample vectors for testing."""
    return {
        "v1": np.array([1.0, 0.0, 0.0]),
        "v2": np.array([0.0, 1.0, 0.0]),
        "v3": np.array([1.0, 1.0, 0.0]) / np.sqrt(2),  # Normalized
        "zero": np.array([0.0, 0.0, 0.0]),
    }


def test_cosine_similarity(sample_vectors):
    """Test cosine similarity computation."""
    v1 = sample_vectors["v1"]
    v2 = sample_vectors["v2"]
    v3 = sample_vectors["v3"]

    # Orthogonal vectors
    assert cosine_similarity(v1, v2) == pytest.approx(0.0)

    # Identical vectors
    assert cosine_similarity(v1, v1) == pytest.approx(1.0)

    # 45 degree angle
    similarity = cosine_similarity(v1, v3)
    assert similarity == pytest.approx(1 / np.sqrt(2), abs=0.01)


def test_cosine_similarity_zero_vectors(sample_vectors):
    """Test cosine similarity with zero vectors."""
    v1 = sample_vectors["v1"]
    zero = sample_vectors["zero"]

    # Zero vector should return 0
    assert cosine_similarity(zero, v1) == 0.0
    assert cosine_similarity(zero, zero) == 0.0


def test_pairwise_cosine_similarity():
    """Test pairwise cosine similarity."""
    embeddings1 = np.array([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
    embeddings2 = np.array([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])

    similarities = pairwise_cosine_similarity(embeddings1, embeddings2)

    assert len(similarities) == 3
    assert similarities[0] == pytest.approx(1.0)  # Same vectors
    assert similarities[1] == pytest.approx(0.0)  # Orthogonal
    # [1,1] vs [0,1] = 1/sqrt(2) * 1 = 1/sqrt(2)
    assert similarities[2] == pytest.approx(1 / np.sqrt(2), abs=0.01)


def test_pairwise_cosine_similarity_zero_norm():
    """Test pairwise similarity with zero norm vectors."""
    embeddings1 = np.array([[1.0, 0.0], [0.0, 0.0]])
    embeddings2 = np.array([[1.0, 0.0], [0.0, 0.0]])

    similarities = pairwise_cosine_similarity(embeddings1, embeddings2)

    assert similarities[0] == pytest.approx(1.0)
    assert similarities[1] == pytest.approx(0.0)  # Zero vectors


def test_embedding_variance():
    """Test embedding variance computation."""
    # Identical embeddings -> zero variance
    embeddings = np.array([[1.0, 2.0], [1.0, 2.0], [1.0, 2.0]])
    assert embedding_variance(embeddings) == pytest.approx(0.0)

    # Varied embeddings
    embeddings = np.array([[1.0, 1.0], [2.0, 2.0], [3.0, 3.0]])
    variance = embedding_variance(embeddings)
    assert variance > 0.0


def test_embedding_variance_empty():
    """Test variance with empty array."""
    embeddings = np.array([])
    assert embedding_variance(embeddings) == 0.0


def test_compute_centroid():
    """Test centroid computation."""
    embeddings = np.array([[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
    centroid = compute_centroid(embeddings)

    expected = np.array([2 / 3, 2 / 3])
    assert np.allclose(centroid, expected)


def test_compute_centroid_empty():
    """Test centroid with empty array."""
    embeddings = np.array([])
    centroid = compute_centroid(embeddings)

    assert len(centroid) == 0


@pytest.fixture
def fake_sentence_transformers(monkeypatch):
    class FakeSentenceTransformer:
        def __init__(self, model_name):
            self.model_name = model_name

        def encode(self, texts, **_kwargs):
            return np.array(
                [[float(len(text)), float(sum(map(ord, text)) % 101)] for text in texts]
            )

    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        types.SimpleNamespace(SentenceTransformer=FakeSentenceTransformer),
    )


def test_embedding_model(fake_sentence_transformers):
    """Test EmbeddingModel wrapper."""
    model = EmbeddingModel("all-MiniLM-L6-v2")

    texts = ["Hello world", "Goodbye world"]
    embeddings = model.encode(texts)

    assert embeddings.shape[0] == 2
    assert embeddings.shape[1] > 0  # Embedding dimension


def test_embedding_model_caching(fake_sentence_transformers):
    """Test embedding caching."""
    model = EmbeddingModel("all-MiniLM-L6-v2")

    texts = ["Test text", "Another text"]

    # First encoding (should cache)
    embeddings1 = model.encode(texts, use_cache=True)

    # Second encoding (should use cache)
    embeddings2 = model.encode(texts, use_cache=True)

    # Should be identical
    assert np.allclose(embeddings1, embeddings2)

    # Clear cache
    model.clear_cache()

    # Third encoding (fresh)
    embeddings3 = model.encode(texts, use_cache=False)

    # Should still be close (model is deterministic)
    assert np.allclose(embeddings1, embeddings3)
